"""Passive Modbus TCP listener for protocol diagnostics."""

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


class VoltoPlusModbusServer:
    """Accept Modbus TCP connections and record frames without replying."""

    def __init__(self, bind_address: str, port: int = DEFAULT_MODBUS_PORT) -> None:
        self.bind_address = bind_address
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._history: deque[dict] = deque(maxlen=MAX_HISTORY)
        self._listeners: set[Callable[[], None]] = set()
        self._writers: set[asyncio.StreamWriter] = set()
        self.connection_count = 0
        self.telegram_count = 0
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
        """Start the passive Modbus TCP listener; never send protocol replies."""
        try:
            self._server = await asyncio.start_server(
                self._handle_client, self.bind_address, self.port
            )
        except OSError as err:
            self.last_error = f"{type(err).__name__}: {err}"
            _LOGGER.warning(
                "VoltoPlus passive Modbus listener could not bind to %s:%s: %s",
                self.bind_address,
                self.port,
                err,
            )
            self._record({"ereignis": "listener_fehler", "fehler": self.last_error})
            return
        self.last_error = None
        _LOGGER.info(
            "VoltoPlus passive Modbus TCP listener active on %s:%s",
            self.bind_address,
            self.port,
        )
        self._record(
            {
                "ereignis": "listener_gestartet",
                "adresse": self.bind_address,
                "port": self.port,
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
        _LOGGER.info("VoltoPlus passive Modbus listener stopped")

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Record incoming MBAP frames without writing any response bytes."""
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
                    _LOGGER.warning(
                        "Invalid Modbus MBAP length %s from %s", length, client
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

                function_code = pdu[0] if pdu else None
                details = self._decode_pdu(pdu)
                self.telegram_count += 1
                self._record(
                    {
                        "ereignis": "modbus_telegramm",
                        "client": client,
                        "transaction_id": transaction_id,
                        "protocol_id": protocol_id,
                        "length": length,
                        "unit_id": unit_id,
                        "function_code": function_code,
                        "funktion_hex": (
                            f"0x{function_code:02X}"
                            if function_code is not None
                            else None
                        ),
                        "details": details,
                        "telegramm_hex": (header + pdu).hex(" "),
                        "antwort_gesendet": False,
                    }
                )
                _LOGGER.info(
                    "VoltoPlus passive Modbus frame from %s: unit=%s function=%s "
                    "data=%s (no response sent)",
                    client,
                    unit_id,
                    f"0x{function_code:02X}" if function_code is not None else "empty",
                    pdu.hex(" "),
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
        result = {"function_name": {
            1: "Read Coils",
            2: "Read Discrete Inputs",
            3: "Read Holding Registers",
            4: "Read Input Registers",
            5: "Write Single Coil",
            6: "Write Single Register",
            15: "Write Multiple Coils",
            16: "Write Multiple Registers",
            23: "Read/Write Multiple Registers",
        }.get(function, "Unknown")}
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
