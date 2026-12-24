# WhatsApp alerts for drivers

Lanecast can send a driver a WhatsApp message when the weather risk on their trip changes. It uses
Meta's **WhatsApp Cloud API** directly; no reseller is needed. Messages are sent only when all of these hold:

- `WHATSAPP_PROVIDER=meta` and the phone number id and access token are set (`check --deploy` warns otherwise);
- the alert is **High or worse**, or says the risk has **eased**;
- the driver is active, has a mobile number, and the dispatcher has recorded their consent
  (Fleet → Drivers → "Send weather alerts on WhatsApp"). Changing the number clears the consent.

Office staff get alerts in the app and, by their own choice, by email; WhatsApp is for drivers only.

## Cost

Meta charges per message. Alerts are *utility* templates; rates differ by country (Pakistan is among
the cheaper markets, the Gulf among the dearer). Check the current rates on Meta's pricing page before a
pilot. In development, `WHATSAPP_PROVIDER=console` (the default) only logs a masked line, so nothing is sent.

## One-time setup

1. In [Meta for Developers](https://developers.facebook.com/), create an app of type **Business** and add
   the **WhatsApp** product. Meta gives you a test number to start with; add a real number for production.
2. Create a **system user** in Business Settings, give it the WhatsApp app, and generate a permanent token
   with `whatsapp_business_messaging`. Put it in `WHATSAPP_ACCESS_TOKEN` (a secret: never commit it).
3. Copy the number's **Phone number ID** into `WHATSAPP_PHONE_NUMBER_ID`.
4. Create the two message templates below, category **Utility**, in each language you use
   (`ur`, `en`, `ar`). Meta has to approve them before they can be sent.

## Templates

Both take four body parameters, always in this order:

| # | Value | Example |
|---|---|---|
| 1 | Route | Karachi → Lahore |
| 2 | Risk level, in the driver's language | High / زیادہ / عالٍ |
| 3 | Where and when, in local time | km 642 · 25 Dec 02:00 PKT |
| 4 | Hazards | fog / low visibility, strong wind |

`lanecast_risk_alert` (`WHATSAPP_TEMPLATE_RISK`), suggested wording:

> **en:** Lanecast weather alert for your trip {{1}}: {{2}} risk ahead at {{3}}. Hazards: {{4}}. Slow down, keep your distance, and call dispatch if unsure.
>
> **ur:** Lanecast موسمی الرٹ، آپ کی ٹرپ {{1}}: آگے {{2}} خطرہ، {{3}} پر۔ خطرات: {{4}}۔ رفتار کم رکھیں، فاصلہ رکھیں، اور شک ہو تو ڈسپیچ کو فون کریں۔

`lanecast_risk_eased` (`WHATSAPP_TEMPLATE_EASED`), suggested wording:

> **en:** Lanecast update for your trip {{1}}: the risk has eased to {{2}} ({{3}}). Drive safe.
>
> **ur:** Lanecast اپڈیٹ، آپ کی ٹرپ {{1}}: خطرہ کم ہو کر {{2}} ہو گیا ({{3}})۔ محفوظ ڈرائیو کریں۔

Keep the parameter count at four if you change the wording, or messages will be rejected.

## Failures and retries

Each message is a `Delivery` row. Network errors and Meta's 5xx/429 answers are retried with back-off,
up to four attempts; other errors (a wrong number, an unapproved template) fail at once. The error is
stored on the row, never the token. Phone numbers appear in logs masked, e.g. `+92••••••4567`.
