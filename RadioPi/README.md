# Internetradio för Raspberry Pi 5 (Bluetooth-hörlurar)

Webbstyrd internetradio. Pi:n spelar upp strömmen med `mpv` och skickar ljudet
via PipeWire till dina Bluetooth-hörlurar. Styr från mobilen på `http://<pi>.local:8080`.

## Installera
Raspberry Pi OS Bookworm (64-bit) med skrivbord eller Lite:

    ./install.sh

## Använda
1. Öppna `http://raspberrypi.local:8080` (eller Pi:ns IP).
2. Sätt hörlurarna i parkopplingsläge, tryck **Sök enheter** och sedan **Anslut**.
3. Välj kanal. Volym och val sparas i `~/.radio_state.json`.

Hörlurarna återansluts automatiskt (kontroll var 15:e sekund) och vid uppstart.

## Egna kanaler
Redigera `stations.json` (`name` + `url`) och starta om: `systemctl --user restart radio`.

## Felsökning
- Loggar: `journalctl --user -u radio -f`
- Ingen Bluetooth: `rfkill unblock bluetooth`, och kontrollera `bluetoothctl show`.
- Ljud i fel enhet: `wpctl status` och `wpctl set-default <id>` för hörlurarna.
- Kanal tyst: prova URL:en med `mpv --no-video <url>`; strömadresser ändras ibland.
- Gränssnittet saknar inloggning – exponera det inte utanför ditt hemnät.
