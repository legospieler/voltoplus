"""Read-only Victron GX-compatible Modbus TCP responder and diagnostics."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime
from typing import Callable

from .const import DEFAULT_MODBUS_PORT

_LOGGER = logging.getLogger(__name__)
MAX_HISTORY = 100
VISIBLE_HISTORY = 20
VICTRON_UNIT_IDS = {0, 100}
READ_FUNCTIONS = {3, 4}
MAX_READ_REGISTERS = 125
GRID_REGISTER_START = 820
GRID_REGISTER_END = 822


def _signed_register(value: float | int) -> int:
    """Encode a signed 16-bit value as its Modbus unsigned wire representation."""
    bounded = max(-32768, min(32767, int(round(value))))
    return bounded & 0xFFFF


class VoltoPlusModbusServer:
    """Serve the synthetic grid power as read-only Victron system registers.

    Victron GX system data uses Unit-ID 100 (Unit-ID 0 is also accepted).
    Registers 820..822 are signed grid power in watts: positive import,
    negative export. No Modbus write function is ever applied.
    """

    def __init__(
        self,
        bind_address: str,
        coordinator,
        port: int = DEFAULT_MODBUS_PORT,
    ) -> None:
        self.bind_address = bind_address
        self.port = port
        self.coordinator = coordinator
        self._server: asyncio.AbstractServer | None = None
        self._history: deque[dict] = deque(maxlen=MAX_HISTORY)
        self._listeners: set[Callable[[], None]] = set()
        self._writers: set[asyncio.StreamWriter] = set()
        self.connection_count = 0
        self.telegram_count = 0
        self.response_count = 0
        self.rejected_write_count = 0
        self.last_error: str | None = None

    @property
    def listening(self) -> bool:
        """Return whether the TCP listener is active."""
        return self._server is not None and self._server.is_serving()

    @property
    def recent_events(self) -> list[dict]:
        """Return the newest diagnostic events first."""
        return list(reversed(self._history))[:VISIBLE_HISTORY]

    def add_listener(self, listener: Callable[[], None]) -> None:
        """Register a callback for diagnostic changes."""
        self._listeners.add(listener)

    def remove_listener(self, listener: Callable[[], None]) -> None:
        """Remove a diagnostic callback."""
        self._listeners.discard(listener)

    def _record(self, event: dict) -> None:
        """Store an event and notify diagnostic entities."""
        event["zeitstempel"] = datetime.now().astimezone().isoformat(
            timespec="milliseconds"
        )
        self._history.append(event)
        for listener in tuple(self._listeners):
            listener()

    async def async_start(self) -> None:
        """Start the Modbus TCP listener."""
        try:
            self._server = await asyncio.start_server(
                self._handle_client, self.bind_address, self.port
            )
        except OSError as err:
            self.last_error = f"{type(err).__name__}: {err}"
            _LOGGER.warning(
                "VoltoPlus Modbus listener could not bind to %s:%s: %s",
                self.bind_address,
                self.port,
                err,
            )
            self._record({"ereignis": "listener_fehler", "fehler": self.last_error})
            return
        self.last_error = None
        _LOGGER.info(
            "VoltoPlus read-only Victron Modbus TCP listener active on %s:%s",
            self.bind_address,
            self.port,
        )
        self._record(
            {
                "ereignis": "listener_gestartet",
                "adresse": self.bind_address,
                "port": self.port,
                "unit_ids": sorted(VICTRON_UNIT_IDS),
                "register": f"{GRID_REGISTER_START}-{GRID_REGISTER_END}",
            }
        )

    async def async_stop(self) -> None:
        """Stop accepting connections and close connected clients."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        for writer in tuple(self._writers):
            writer.close()
        if self._writers:
            await asyncio.gather(
                *(writer.wait_closed() for writer in tuple(self._writers)),
                return_exceptions=True,
            )
        self._writers.clear()
        _LOGGER.info("VoltoPlus Modbus TCP listener stopped")

    def _registers(self) -> dict[int, int]:
        """Build the current Victron system grid-power register values."""
        data = self.coordinator.data or {}
        try:
            # VoltoPlus P is positive for export; Victron grid registers are
            # positive for import. Model the balanced three-phase system.
            feed_in_w = float(data.get("P", 0.0))
        except (TypeError, ValueError):
            feed_in_w = 0.0
        per_phase_grid_w = -feed_in_w / 3.0
        value = _signed_register(per_phase_grid_w)
        return {
            GRID_REGISTER_START: value,
            GRID_REGISTER_START + 1: value,
            GRID_REGISTER_END: value,
        }

    @classmethod
    def build_response(
        cls,
        transaction_id: int,
        protocol_id: int,
        unit_id: int,
        pdu: bytes,
        data: dict,
    ) -> tuple[bytes, dict]:
        """Build a Modbus TCP response and structured diagnostic details."""
        details = cls._decode_pdu(pdu)
        if protocol_id != 0:
            return b"", {**details, "fehler": "unsupported_protocol_id"}

        if unit_id not in VICTRON_UNIT_IDS:
            response_pdu = bytes((pdu[0] | 0x80, 0x0B)) if pdu else b""
            details["exception"] = "gateway_target_device_failed"
            return cls._frame(transaction_id, unit_id, response_pdu), details

        if not pdu:
            return cls._frame(transaction_id, unit_id, b"\x80\x03"), {
                **details,
                "exception": "illegal_data_value",
            }

        function = pdu[0]
        if function not in READ_FUNCTIONS:
            if function in (5, 6, 15, 16, 22, 23):
                details["write_rejected"] = True
                details["exception"] = "illegal_function"
            else:
                details["exception"] = "illegal_function"
            return cls._frame(
                transaction_id, unit_id, bytes((function | 0x80, 0x01))
            ), details

        if len(pdu) != 5:
            details["exception"] = "illegal_data_value"
            return cls._frame(
                transaction_id, unit_id, bytes((function | 0x80, 0x03))
            ), details

        start = int.from_bytes(pdu[1:3], "big")
        quantity = int.from_bytes(pdu[3:5], "big")
        if quantity < 1 or quantity > MAX_READ_REGISTERS or start + quantity > 65536:
            details["exception"] = "illegal_data_value"
            return cls._frame(
                transaction_id, unit_id, bytes((function | 0x80, 0x03))
            ), details

        registers = cls._registers_from_data(data)
        requested = range(start, start + quantity)
        if any(address not in registers for address in requested):
            details["exception"] = "illegal_data_address"
            return cls._frame(
                transaction_id, unit_id, bytes((function | 0x80, 0x02))
            ), details

        values = [registers[address] for address in requested]
        register_bytes = b"".join(value.to_bytes(2, "big") for value in values)
        response_pdu = bytes((function, len(register_bytes))) + register_bytes
        details["register_values"] = {
            str(address): (
                value - 65536 if value >= 32768 else value
            )
            for address, value in zip(requested, values)
        }
        return cls._frame(transaction_id, unit_id, response_pdu), details

    @staticmethod
    def _registers_from_data(data: dict) -> dict[int, int]:
        """Return the three supported signed Victron grid registers."""
        try:
            feed_in_w = float(data.get("P", 0.0))
        except (TypeError, ValueError):
            feed_in_w = 0.0
        per_phase_grid_w = _signed_register(-feed_in_w / 3.0)
        return {
            GRID_REGISTER_START: per_phase_grid_w,
            GRID_REGISTER_START + 1: per_phase_grid_w,
            GRID_REGISTER_END: per_phase_grid_w,
        }

    @staticmethod
    def _frame(transaction_id: int, unit_id: int, pdu: bytes) -> bytes:
        """Wrap a PDU in a Modbus TCP MBAP header."""
        length = len(pdu) + 1
        return (
            transaction_id.to_bytes(2, "big")
            + b"\x00\x00"
            + length.to_bytes(2, "big")
            + bytes((unit_id,))
            + pdu
        )

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Read MBAP frames, answer supported reads and reject all writes."""
        peer = writer.get_extra_info("peername")
        client = str(peer[0]) if isinstance(peer, tuple) and peer else str(peer)
        self.connection_count += 1
        self._writers.add(writer)
        self._record({"ereignis": "verbindung", "client": client})
        _LOGGER.info("VoltoPlus Modbus TCP connection from %s", client)
        try:
            while True:
                try:
                    header = await reader.readexactly(7)
                except asyncio.IncompleteReadError:
                    break

                transaction_id = int.from_bytes(header[0:2], "big")
                protocol_id = int.from_bytes(header[2:4], "big")
                length = int.from_bytes(header[4:6], "big")
                unit_id = header[6]
                if length < 2 or length > 254:
                    self._record(
                        {
                            "ereignis": "ungueltiger_mbap_header",
                            "client": client,
                            "header_hex": header.hex(" "),
                            "length": length,
                        }
                    )
                    break

                try:
                    pdu = await reader.readexactly(length - 1)
                except asyncio.IncompleteReadError as err:
                    self._record(
                        {
                            "ereignis": "unvollstaendiges_telegramm",
                            "client": client,
                            "header_hex": header.hex(" "),
                            "empfangen_hex": err.partial.hex(" "),
                        }
                    )
                    break

                self.telegram_count += 1
                response, details = self.build_response(
                    transaction_id, protocol_id, unit_id, pdu,
                    self.coordinator.data or {},
                )
                is_write = bool(details.get("write_rejected"))
                if is_write:
                    self.rejected_write_count += 1
                event = {
                    "ereignis": "modbus_telegramm",
                    "client": client,
                    "transaction_id": transaction_id,
                    "protocol_id": protocol_id,
                    "length": length,
                    "unit_id": unit_id,
                    "function_code": pdu[0] if pdu else None,
                    "details": details,
                    "telegramm_hex": (header + pdu).hex(" "),
                    "antwort_gesendet": bool(response),
                    "antwort_hex": response.hex(" ") if response else None,
                }
                if response:
                    writer.write(response)
                    await writer.drain()
                    self.response_count += 1
                self._record(event)
                _LOGGER.info(
                    "VoltoPlus Modbus request from %s: unit=%s function=%s response=%s",
                    client,
                    unit_id,
                    pdu[0] if pdu else None,
                    bool(response),
                )
        except (ConnectionError, OSError) as err:
            _LOGGER.debug("VoltoPlus Modbus client %s disconnected: %s", client, err)
        finally:
            self._writers.discard(writer)
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
            self._record({"ereignis": "verbindung_beendet", "client": client})

    @staticmethod
    def _decode_pdu(pdu: bytes) -> dict:
        """Decode common Modbus function-code address fields for diagnostics."""
        if not pdu:
            return {}
        function = pdu[0]
        result = {
            "function_name": {
                1: "Read Coils",
                2: "Read Discrete Inputs",
                3: "Read Holding Registers",
                4: "Read Input Registers",
                5: "Write Single Coil",
                6: "Write Single Register",
                15: "Write Multiple Coils",
                16: "Write Multiple Registers",
                23: "Read/Write Multiple Registers",
            }.get(function, "Unknown")
        }
        if function in (1, 2, 3, 4, 5, 6, 15, 16, 23) and len(pdu) >= 5:
            result["start_address"] = int.from_bytes(pdu[1:3], "big")
            result["quantity_or_value"] = int.from_bytes(pdu[3:5], "big")
        if function in (15, 16) and len(pdu) >= 6:
            result["byte_count"] = pdu[5]
        if function == 23 and len(pdu) >= 10:
            result["write_start_address"] = int.from_bytes(pdu[5:7], "big")
            result["write_quantity"] = int.from_bytes(pdu[7:9], "big")
            result["byte_count"] = pdu[9]
        return result
