# ÖkoFEN EVCC Zähler Simulator

Home-Assistant-Integration zur Simulation eines Netz-Zählers für eine ÖkoFEN Pelletronic. EVCC gibt den gewünschten Heizstrom vor. Daraus berechnet die Integration eine virtuelle Netzleistung und stellt sie über die Fronius Solar API bereit.

## Entitäten

| Entität | Bedeutung |
| --- | --- |
| `number.voltoplus_heater_max_current` | Von EVCC vorgegebener Heizstrom-Sollwert in A (0–16 A, Schritte 0,1 A) |
| `number.voltoplus_additional_power_offset` | Einstellbarer zusätzlicher Leistungs-Offset in W |
| `sensor.voltoplus_active_power` | Simulierte Netzleistung in W; positiv = Einspeisung, negativ = Netzbezug |
| `sensor.voltoplus_voltage_l1` bis `sensor.voltoplus_voltage_l3` | Simulierte Netzspannung je Phase |
| `sensor.voltoplus_current_l1` bis `sensor.voltoplus_current_l3` | Simulierter Netzstrom je Phase |
| `sensor.voltoplus_status` | ÖkoFEN-Status für EVCC: B im Bereitschaftszustand, C bei gemeldetem Power2Heat-Verbrauch |
| `switch.voltoplus_heater_enable` | Manuelle Freigabe/Sperre der simulierten Heizstab-Leistung |
| `binary_sensor.voltoplus_heater_enabled` | Rückmeldung der Heizstab-Freigabe |
| `sensor.voltoplus_http_requests` | Diagnose der eingehenden Fronius-API-Anfragen |

Die Entity-IDs und der Integrations-Domain bleiben aus Kompatibilitätsgründen unverändert. Die Anzeigenamen in Home Assistant lauten „ÖkoFEN EVCC Zähler Simulator“ und die oben beschriebenen verständlichen Bezeichnungen.

## Leistungsberechnung

- EVCC liefert den Gesamtstrom-Sollwert in Ampere.
- Der Sollwert wird mit 230 W/A in eine virtuelle Leistung umgerechnet.
- Der konfigurierbare zusätzliche Leistungs-Offset wird addiert.
- Der tatsächlich von ÖkoFEN gemeldete Power2Heat-Verbrauch wird abgezogen.
- Der konfigurierte ÖkoFEN Leistungsoffset wird nicht in die Berechnung eingerechnet.
- Bei gesperrtem Heizstab oder 0 A Sollwert wird kein virtueller Überschuss erzeugt.

Die virtuelle Leistung bleibt vorzeichenbehaftet: Ein negativer Wert bildet Netzbezug ab und wird nicht auf null begrenzt. Die simulierten Phasenwerte werden entsprechend der aktuellen Implementierung auf L1 ausgegeben; L2 und L3 melden 0.

## Fronius Solar API

Der integrierte HTTP-Server stellt die für die ÖkoFEN-Kommunikation benötigten Fronius-Solar-API-Endpunkte bereit:

- `/solar_api/GetAPIVersion.cgi`
- `/solar_api/v1/GetPowerFlowRealtimeData.fcgi`
- `/solar_api/v1/GetInverterInfo.cgi`
- `/solar_api/v1/GetActiveDeviceInfo.cgi?DeviceClass=System`

Die Fronius-Vorzeichenkonvention wird berücksichtigt: `Site.P_Grid` ist das negative Gegenstück zur simulierten Netzleistung. Es werden keine Modbus-TCP- oder VoltoPlus-JSON-API-Endpunkte angeboten.

## Installation

### HACS

Das Repository `legospieler/voltoplus` als benutzerdefiniertes Repository vom Typ „Integration“ hinzufügen, installieren und Home Assistant neu starten. Anschließend unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **ÖkoFEN EVCC Zähler Simulator** suchen.

### Manuell

Den Ordner `custom_components/voltoplus` in das Home-Assistant-Konfigurationsverzeichnis kopieren und Home Assistant neu starten.

## Konfiguration

Bei der Einrichtung werden die Bind-Adresse und der HTTP-Port sowie zwei ÖkoFEN-Sensoren ausgewählt:

- **Power2Heat-Leistung:** tatsächlicher, von ÖkoFEN gemeldeter Verbrauch des Heizstabs.
- **Leistungsoffset:** ÖkoFEN-Konfigurationswert. Er wird zur Anzeige/Konfiguration ausgewählt, aber nicht von der virtuellen Leistung abgezogen oder addiert.

Der HTTP-Server lauscht standardmäßig auf `0.0.0.0:80`. Den Endpunkt nicht ungeschützt im öffentlichen Internet bereitstellen.

## Entwicklung und Tests

```bash
python -m pip install pytest aiohttp
python -m pytest -q
```

## Lizenz

AGPL-3.0-only
