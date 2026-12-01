# Hokejka a puk – sledovanie termínov

Každých ~10 minút skontroluje [Veolia Arénu Draždiak](https://petrzalkasportuje.sk/events/arena-drazdiak-korculovanie/)
a pošle push notifikáciu, keď:

- **pribudne nový termín** „Hokejka a puk“ (sleduje najbližších 14 dní, nastaviteľné cez `DAYS_AHEAD`),
- **uvoľní sa miesto** vo vypredanom termíne (niekto zrušil rezerváciu).

Kontrola beží na GitHub Actions. Zistené termíny sa ukladajú do `state.json`.

## Nastavenie (5 minút)

1. **Aplikácia ntfy** – nainštaluj si [ntfy](https://ntfy.sh) (Android / iOS) a prihlás sa na odber
   témy s ťažko uhádnuteľným názvom, napr. `hokejka-draz-7f3k9q2m`
   (téma je verejná, kto pozná názov, vidí správy).
2. **Secret v GitHube** – *Settings → Secrets and variables → Actions → New repository secret*:
   - `NTFY_TOPIC` = názov témy z kroku 1
3. **Prvé spustenie** – *Actions → Hokejka a puk – sledovanie → Run workflow*.
   Prvý beh pošle notifikáciu „Sledovanie spustené“ so zoznamom aktuálnych termínov.

### Voliteľne Telegram

Vytvor bota cez [@BotFather](https://t.me/BotFather), napíš mu správu a pridaj secrets
`TELEGRAM_BOT_TOKEN` a `TELEGRAM_CHAT_ID`.

## Poznámky

- Repozitár odporúčam **verejný** – GitHub Actions sú vtedy bez limitu minút.
  Pri súkromnom repozitári (2 000 min/mesiac) zmeň v `.github/workflows/watch.yml` cron na `*/30 * * * *`.
- Ak sa web zmení a kontrola zlyhá, GitHub ti pošle e-mail o neúspešnom behu.
- Lokálny test: `python3 watch.py` (bez nastavených secrets len vypíše správy).
