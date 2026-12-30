# SolarEdge EMS voor Home Assistant (0.1.0, MVP)

[English](README.md) | **Nederlands**

De thuisaccu is leidend: verbruikers draaien als de accu uit het net laadt of bij zonoverschot, en stoppen als de accu ontlaadt. Werkt met entiteiten die al in Home Assistant zitten, op 1-fase en 3-fase aansluitingen.

## Installeren
1. Kopieer `custom_components/solaredge_ems` naar je `config`-map (of voeg de repository in HACS toe als *Integratie*) en herstart Home Assistant (2025.4 of nieuwer).
2. *Instellingen → Apparaten & diensten → Integratie toevoegen → SolarEdge EMS*. Kies je sensoren en controleer wat een positieve waarde betekent.
3. Kies op de integratiepagina **Verbruiker toevoegen**, één keer per apparaat.
4. Ververs de browser en voeg de kaart **SolarEdge EMS** toe.

Het EMS start in de **proefstand**: het schakelt niets en logt alleen. Zet je oude automatiseringen uit voordat je de proefstand uitschakelt.

## Typen verbruikers
| Type | Bedient | Instellingen |
|---|---|---|
| Aan/uit | switch, input_boolean, light, fan | entiteit |
| Modus | select, input_select | draai-optie, stop-optie |
| Instelwaarde | climate, number, input_number | waarde tijdens draaien, normale waarde |

## Regels per verbruiker
- Prioriteit, verwacht vermogen, fase, draaien op goedkope stroom en/of zonoverschot, minimale aan- en uittijd.
- **Alleen beschikbaar als**: bijvoorbeeld een stekkersensor.
- **Klaar om**: tijden en dagen. Met prijzen worden de goedkoopste uren ervoor gebruikt, anders de laatst mogelijke start.
- **Draaitijd of doel**: maximale draaitijd, of een doelsensor (met capaciteit als die in procenten is).
- **Vol-controle**: meet de vermogenssensor na de ingestelde tijd minder dan de grens, dan is de verbruiker vol.
- **Extra acties** bij start en stop, voor apparaten die apart gewekt moeten worden.

## Toestanden
- **Goedkoop**: accu laadt terwijl het net levert, of de accu is vol en de prijs is er een waarbij een lege accu zou laden.
- **Zonoverschot**: teruglevering boven de drempel, verdeeld op prioriteit.
- **Accu ontlaadt**: verbruikers stoppen, behalve bij een garantierun.

**Accubescherming** (optie) zet de ontlaadlimiet op 0 tijdens een garantierun en daarna terug. Test of je omvormer die limiet in de huidige stuurmodus volgt. Vaak schrijven naar omvormerinstellingen kan het geheugen slijten.

## Prijzen
Elke sensor met een lijst in `prices`, `raw_today`/`raw_tomorrow` of `data`, of de EnergyZero-integratie. All-in = (prijs + kosten) x (1 + btw).

## Beperkingen van deze versie
- Eén set klaar-tijden per verbruiker (gelijk op alle gekozen dagen).
- De vol-controle gebeurt bij het starten; er is nog geen aparte periodieke peiling.
- De planning gaat uit van eigen verbruik; terugleverprijzen en de prijsgrafiek van SolarEdge Forecast zitten er nog niet in.
- Geen beveiliging: de hoofdzekeringcontrole geldt alleen bij het starten en schakelt draaiende verbruikers niet af.
- Zet **Slim sturen** uit voordat je een draaiende verbruiker verwijdert.
