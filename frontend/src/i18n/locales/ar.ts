import type { Messages } from "./en";

/** العربية */
export const ar: Messages = {
  brand: {
    tagline: "توجيه الشاحنات الثقيلة حسب الطقس",
  },
  language: {
    label: "اللغة",
  },
  theme: {
    toLight: "التبديل إلى الوضع الفاتح",
    toDark: "التبديل إلى الوضع الداكن",
    light: "الوضع الفاتح",
    dark: "الوضع الداكن",
  },
  share: {
    button: "مشاركة",
    copied: "تم النسخ",
    title: "نسخ رابط هذه الرحلة",
  },
  trip: {
    edit: "تعديل الرحلة",
    summary: "{{when}} · {{load}} lb · كل {{interval}} mi",
  },
  recommendation: {
    take: "اسلك {{name}}",
    hold: "أجّل الانطلاق",
  },
  checkpoints: {
    heading: "نقاط فحص {{name}}",
    count: "{{n}} فحوصات للطقس · كل {{interval}} mi",
  },
  legend: {
    label: "مفتاح المخاطر",
  },
  risk: {
    low: "منخفض",
    moderate: "متوسط",
    high: "مرتفع",
    severe: "شديد",
    no_travel: "ممنوع السفر",
  },
  empty: {
    title: "خطّط لرحلة لمقارنة ثلاثة مسارات",
    body: "تستخدم كل نقطة فحص توقعات الساعة التي تصل فيها شاحنتك إليها.",
  },
  footer: {
    credits: "التوجيه: Valhalla / OSRM · الطقس: Open-Meteo · الأماكن: Photon / OSM · الخريطة: OpenFreeMap",
  },
  errors: {
    unexpected: "حدث خطأ ما. يرجى إعادة تحميل الصفحة.",
    reload: "إعادة التحميل",
  },
};
