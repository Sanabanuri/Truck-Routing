/**
 * Help articles, per language. Short on purpose: each answers one question a
 * dispatcher or driver asks, in the words the app itself uses.
 */
export interface Article {
  id: string;
  title: string;
  body: string[];
  code?: string;
}

type Lang = "en" | "ur" | "ar";

const API_EXAMPLE = `curl https://<your-lanecast-address>/api/v1/trips?status=in_progress \\
  -H "Authorization: Bearer lc_…"

# Verify a webhook (Python)
import hmac, hashlib
t, v1 = dict(p.split("=", 1) for p in signature.split(",")).values()
expected = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
ok = hmac.compare_digest(expected, v1) and abs(time.time() - int(t)) < 300`;

export const ARTICLES: Record<Lang, Article[]> = {
  en: [
    {
      id: "start",
      title: "Plan your first trip",
      body: [
        "Enter where the truck leaves from, where it's going and when. Pick a saved vehicle, or set the weight, height and axles: routes then respect truck limits where truck routing is available.",
        "Lanecast compares up to three routes and checks the forecast at regular points along each, for the hour the truck reaches that point. The recommended route is the one with the least time at High risk or worse.",
      ],
    },
    {
      id: "risk",
      title: "What the risk levels mean",
      body: [
        "Each checkpoint is Low, Moderate, High, Severe or No travel, from wind, gusts, rain, snow, visibility, heat, dust and flooding. The worst factor sets the level.",
        "Thresholds follow the region the trip starts in (Pakistan, UAE, Saudi Arabia or International), so fog on the M-2 and dust on the Riyadh highway are judged by local standards.",
      ],
    },
    {
      id: "when",
      title: "Choosing when to leave",
      body: [
        "Under each plan, departure options show how the same trip looks if it leaves a few hours later. The safest one is marked.",
        "The heatmap shows the next 48 hours across the region: drag the time slider to see fog, rain or dust move.",
      ],
    },
    {
      id: "alerts",
      title: "Alerts, notifications and the morning summary",
      body: [
        "Saved trips are re-checked every hour until they arrive. When the risk ahead rises or eases, the fleet team gets an alert in the app, by email, and as a notification on devices where they turned notifications on. Drivers can get WhatsApp messages.",
        "Each morning around 5 am, the team gets one email with the weather on every trip leaving or on the road in the next 24 hours, worst first. Turn it off under Settings → Your alerts.",
      ],
    },
    {
      id: "driver",
      title: "The driver app",
      body: [
        "Drivers open Lanecast on their phone and see only their own trips: the risk ahead, where it is, and what to do. They tap Start when they leave and I've arrived at the end.",
        "On the road, Report a problem tells the fleet team about a closed road, an accident, flooding or worse weather than forecast, with the phone's position if it shares one. The last trips stay readable without a signal.",
      ],
    },
    {
      id: "approval",
      title: "Safety approval",
      body: [
        "Owners can require a safety officer's approval for trips at a chosen risk level or worse. Such trips can't be started until someone approves them; a refusal is shown to the driver with its reason.",
      ],
    },
    {
      id: "closures",
      title: "Road closures and city truck bans",
      body: [
        "Closures in force are drawn as rings on the maps: red when the road is shut, amber for a restriction or an incident. A route through a closed road is ranked last whatever the weather.",
        "Some cities keep heavy trucks out at set hours. When a route would be inside such a city while the ban is in force, the route card says so and when you'd be there. Leaving at another time usually avoids it.",
      ],
    },
    {
      id: "reports",
      title: "Reports and exports",
      body: [
        "Reports summarise a period: trips, distance, how much of it was at High risk or worse, and approvals. Download every trip as CSV for Excel, or as a PDF to print or send on.",
        "Owners can download everything the company has stored with us under Settings → Your company's data.",
      ],
    },
    {
      id: "api",
      title: "API and webhooks",
      body: [
        "On the Business plan, owners make API keys under Settings. A read key lists trips and vehicles; a write key can also create and plan trips. Send it as Authorization: Bearer <key> to /api/v1/trips, /api/v1/trips/<id>, /api/v1/trips/<id>/plan and /api/v1/vehicles.",
        "Webhooks POST signed JSON to your https address when a trip's risk changes, a trip starts or finishes, or a driver reports a problem. Check the Lanecast-Signature header with your signing secret, and reject messages older than five minutes.",
      ],
      code: API_EXAMPLE,
    },
  ],
  ur: [
    {
      id: "start",
      title: "اپنا پہلا سفر پلان کریں",
      body: [
        "ٹرک کہاں سے نکلے گا، کہاں جائے گا اور کب، یہ درج کریں۔ محفوظ گاڑی چنیں یا وزن، اونچائی اور ایکسل خود لکھیں: جہاں ٹرک روٹنگ دستیاب ہو، راستے ٹرک کی حدود کا خیال رکھتے ہیں۔",
        "Lanecast تین تک راستوں کا موازنہ کرتا ہے اور ہر راستے پر مقررہ فاصلوں پر اس وقت کا موسم دیکھتا ہے جب ٹرک وہاں پہنچے گا۔ تجویز کردہ راستہ وہ ہے جس پر سب سے کم وقت زیادہ یا اس سے بڑے خطرے میں گزرے۔",
      ],
    },
    {
      id: "risk",
      title: "خطرے کے درجوں کا مطلب",
      body: [
        "ہر چیک پوائنٹ کم، درمیانہ، زیادہ، شدید یا سفر نہ کریں ہوتا ہے، جو ہوا، جھکڑ، بارش، برف، حدِ نگاہ، گرمی، گرد اور سیلاب سے طے ہوتا ہے۔ سب سے بُرا عنصر درجہ طے کرتا ہے۔",
        "حدیں اس خطے کے مطابق ہیں جہاں سے سفر شروع ہو (پاکستان، امارات، سعودی عرب یا بین الاقوامی)، تاکہ M-2 کی دھند اور ریاض ہائی وے کی گرد مقامی معیار سے پرکھی جائے۔",
      ],
    },
    {
      id: "when",
      title: "کب نکلیں",
      body: [
        "ہر پلان کے نیچے روانگی کے دوسرے وقت دکھائے جاتے ہیں کہ چند گھنٹے بعد نکلنے پر وہی سفر کیسا ہوگا۔ سب سے محفوظ وقت پر نشان ہوتا ہے۔",
        "ہیٹ میپ اگلے 48 گھنٹوں کا موسم پورے خطے پر دکھاتا ہے: وقت کی سلائیڈر کھینچ کر دھند، بارش یا گرد کی حرکت دیکھیں۔",
      ],
    },
    {
      id: "alerts",
      title: "الرٹس، نوٹیفکیشن اور صبح کا خلاصہ",
      body: [
        "محفوظ سفر پہنچنے تک ہر گھنٹے دوبارہ چیک ہوتے ہیں۔ آگے کا خطرہ بڑھے یا کم ہو تو فلیٹ ٹیم کو ایپ میں، ای میل پر اور ان ڈیوائسز پر نوٹیفکیشن ملتا ہے جہاں انہوں نے اسے چالو کیا ہو۔ ڈرائیوروں کو واٹس ایپ پیغام مل سکتا ہے۔",
        "ہر صبح تقریباً 5 بجے ٹیم کو ایک ای میل ملتی ہے جس میں اگلے 24 گھنٹوں میں نکلنے والے یا سڑک پر موجود ہر سفر کا موسم ہوتا ہے، سب سے خطرناک پہلے۔ اسے سیٹنگز ← آپ کے الرٹس میں بند کریں۔",
      ],
    },
    {
      id: "driver",
      title: "ڈرائیور ایپ",
      body: [
        "ڈرائیور فون پر Lanecast کھولتے ہیں اور صرف اپنے سفر دیکھتے ہیں: آگے کا خطرہ، کہاں ہے اور کیا کریں۔ نکلتے وقت شروع کریں اور آخر میں پہنچ گیا دبائیں۔",
        "سڑک پر راستے کا مسئلہ بتائیں سے فلیٹ ٹیم کو بند سڑک، حادثے، سیلابی پانی یا پیش گوئی سے خراب موسم کی اطلاع جاتی ہے، فون جگہ بتائے تو اس کے ساتھ۔ آخری سفر سگنل کے بغیر بھی پڑھے جا سکتے ہیں۔",
      ],
    },
    {
      id: "approval",
      title: "حفاظتی منظوری",
      body: [
        "مالکان چنے ہوئے خطرے یا اس سے زیادہ والے سفروں کے لیے سیفٹی افسر کی منظوری لازمی کر سکتے ہیں۔ منظوری کے بغیر ایسا سفر شروع نہیں ہو سکتا؛ انکار کی صورت میں ڈرائیور کو وجہ دکھائی جاتی ہے۔",
      ],
    },
    {
      id: "closures",
      title: "سڑکوں کی بندش اور شہروں میں ٹرک پابندی",
      body: [
        "نافذ بندشیں نقشوں پر دائروں سے دکھائی جاتی ہیں: سڑک بند ہو تو سرخ، پابندی یا حادثہ ہو تو نارنجی۔ بند سڑک سے گزرنے والا راستہ موسم جیسا بھی ہو آخری نمبر پر آتا ہے۔",
        "کچھ شہر مقررہ اوقات میں بھاری ٹرکوں کو اندر نہیں آنے دیتے۔ اگر راستہ پابندی کے وقت ایسے شہر سے گزرے تو روٹ کارڈ پر بتایا جاتا ہے کہ آپ کب وہاں ہوں گے۔ کسی اور وقت نکلنا عموماً اس سے بچا لیتا ہے۔",
      ],
    },
    {
      id: "reports",
      title: "رپورٹس اور ایکسپورٹ",
      body: [
        "رپورٹس کسی مدت کا خلاصہ دیتی ہیں: سفر، فاصلہ، اس کا کتنا حصہ زیادہ یا اس سے بڑے خطرے میں تھا، اور منظوریاں۔ ہر سفر CSV میں Excel کے لیے، یا PDF میں پرنٹ یا آگے بھیجنے کے لیے ڈاؤن لوڈ کریں۔",
        "مالکان سیٹنگز ← آپ کی کمپنی کا ڈیٹا سے کمپنی کا سارا محفوظ ڈیٹا ڈاؤن لوڈ کر سکتے ہیں۔",
      ],
    },
    {
      id: "api",
      title: "API اور ویب ہُکس",
      body: [
        "بزنس پلان پر مالکان سیٹنگز میں API کیز بناتے ہیں۔ پڑھنے والی کی سفر اور گاڑیاں دکھاتی ہے؛ لکھنے والی کی سفر بنا اور پلان بھی کر سکتی ہے۔ اسے Authorization: Bearer <key> کی صورت میں /api/v1/trips، /api/v1/trips/<id>، /api/v1/trips/<id>/plan اور /api/v1/vehicles پر بھیجیں۔",
        "ویب ہُکس دستخط شدہ JSON آپ کے https پتے پر بھیجتے ہیں جب سفر کا خطرہ بدلے، سفر شروع یا مکمل ہو، یا ڈرائیور مسئلہ بتائے۔ Lanecast-Signature ہیڈر کو اپنے دستخطی راز سے جانچیں اور پانچ منٹ سے پرانے پیغام رد کریں۔",
      ],
      code: API_EXAMPLE,
    },
  ],
  ar: [
    {
      id: "start",
      title: "خطط لرحلتك الأولى",
      body: [
        "أدخل مكان انطلاق الشاحنة ووجهتها وموعدها. اختر مركبة محفوظة أو حدد الوزن والارتفاع والمحاور، فتراعي المسارات حدود الشاحنات حيث يتوفر توجيه الشاحنات.",
        "يقارن Lanecast حتى ثلاثة مسارات ويفحص التوقعات على نقاط منتظمة في كل منها، للساعة التي تصل فيها الشاحنة إلى النقطة. المسار الموصى به هو الأقل وقتًا عند خطر مرتفع أو أشد.",
      ],
    },
    {
      id: "risk",
      title: "معنى مستويات الخطر",
      body: [
        "كل نقطة فحص منخفضة أو متوسطة أو مرتفعة أو شديدة أو لا سفر، بحسب الرياح والهبات والمطر والثلج والرؤية والحرارة والغبار والفيضانات. أسوأ عامل يحدد المستوى.",
        "تتبع الحدود منطقة انطلاق الرحلة (باكستان أو الإمارات أو السعودية أو دولي)، فيُقاس ضباب طريق M-2 وغبار طريق الرياض بمعايير محلية.",
      ],
    },
    {
      id: "when",
      title: "اختيار وقت الانطلاق",
      body: [
        "تحت كل خطة تظهر أوقات انطلاق بديلة توضح حال الرحلة نفسها لو انطلقت بعد ساعات. الأكثر أمانًا مُعلَّم.",
        "تعرض الخريطة الحرارية الـ48 ساعة القادمة على المنطقة كلها: اسحب شريط الوقت لترى حركة الضباب أو المطر أو الغبار.",
      ],
    },
    {
      id: "alerts",
      title: "التنبيهات والإشعارات والملخص الصباحي",
      body: [
        "يُعاد فحص الرحلات المحفوظة كل ساعة حتى الوصول. إذا ارتفع الخطر أمامها أو انخفض، يتلقى فريق الأسطول تنبيهًا في التطبيق وبالبريد وإشعارًا على الأجهزة التي فُعّلت فيها الإشعارات. ويمكن للسائقين تلقي رسائل واتساب.",
        "كل صباح نحو الخامسة يتلقى الفريق بريدًا واحدًا بطقس كل رحلة تنطلق أو على الطريق خلال الـ24 ساعة القادمة، الأخطر أولًا. أوقفه من الإعدادات ← تنبيهاتك.",
      ],
    },
    {
      id: "driver",
      title: "تطبيق السائق",
      body: [
        "يفتح السائقون Lanecast على هواتفهم ويرون رحلاتهم فقط: الخطر أمامهم ومكانه وما يجب فعله. يضغطون ابدأ عند الانطلاق ووصلت في النهاية.",
        "على الطريق، يُبلغ زر أبلغ عن مشكلة فريق الأسطول عن طريق مغلق أو حادث أو فيضان أو طقس أسوأ من المتوقع، مع موقع الهاتف إن شاركه. وتبقى آخر الرحلات مقروءة دون إشارة.",
      ],
    },
    {
      id: "approval",
      title: "موافقة السلامة",
      body: [
        "يمكن للمالكين اشتراط موافقة مسؤول السلامة على الرحلات عند مستوى خطر محدد أو أشد. لا تبدأ هذه الرحلات قبل الموافقة، ويُعرض الرفض على السائق مع سببه.",
      ],
    },
    {
      id: "closures",
      title: "إغلاق الطرق وحظر الشاحنات في المدن",
      body: [
        "تظهر الإغلاقات السارية كدوائر على الخرائط: حمراء إذا أُغلق الطريق، وكهرمانية للقيود أو الحوادث. المسار الذي يمر بطريق مغلق يأتي أخيرًا مهما كان الطقس.",
        "تمنع بعض المدن الشاحنات الثقيلة في ساعات محددة. إذا كان المسار سيمر بمدينة كهذه أثناء الحظر، تذكر بطاقة المسار ذلك ومتى ستكون هناك. الانطلاق في وقت آخر يتجنبه غالبًا.",
      ],
    },
    {
      id: "reports",
      title: "التقارير والتصدير",
      body: [
        "تلخص التقارير فترة ما: الرحلات والمسافة وكم منها كان عند خطر مرتفع أو أشد والموافقات. نزّل كل رحلة بصيغة CSV لبرنامج Excel أو PDF للطباعة أو الإرسال.",
        "يمكن للمالكين تنزيل كل ما تحفظه الشركة لدينا من الإعدادات ← بيانات شركتك.",
      ],
    },
    {
      id: "api",
      title: "واجهة API وخطافات الويب",
      body: [
        "في باقة الأعمال ينشئ المالكون مفاتيح API من الإعدادات. مفتاح القراءة يعرض الرحلات والمركبات، ومفتاح الكتابة ينشئ الرحلات ويخطط لها أيضًا. أرسله بصيغة Authorization: Bearer <key> إلى ‎/api/v1/trips و‎/api/v1/trips/<id> و‎/api/v1/trips/<id>/plan و‎/api/v1/vehicles.",
        "ترسل خطافات الويب JSON موقّعًا إلى عنوان https لديك عند تغيّر خطر رحلة أو بدئها أو انتهائها أو إبلاغ سائق عن مشكلة. تحقق من ترويسة Lanecast-Signature بسر التوقيع وارفض الرسائل الأقدم من خمس دقائق.",
      ],
      code: API_EXAMPLE,
    },
  ],
};
