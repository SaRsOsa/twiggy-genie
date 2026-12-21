import type { Allergen, City, Diet, OrderStage } from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export const TOKEN_STORAGE_KEY = "twiggy_genie_jwt";
export const SESSION_STORAGE_KEY = "twiggy_genie_session_id";
export const TTS_STORAGE_KEY = "twiggy_genie_tts_enabled";
export const VOICE_LANG_STORAGE_KEY = "twiggy_genie_voice_lang";

export const CITIES: ReadonlyArray<{ value: City; defaultAddress: string }> = [
  { value: "Bengaluru", defaultAddress: "MG Road, Bengaluru, Karnataka" },
  { value: "Chennai", defaultAddress: "Anna Salai, Chennai, Tamil Nadu" },
  { value: "Delhi", defaultAddress: "Connaught Place, New Delhi, Delhi" },
  { value: "Hyderabad", defaultAddress: "Banjara Hills, Hyderabad, Telangana" },
  { value: "Mumbai", defaultAddress: "Bandra West, Mumbai, Maharashtra" },
  { value: "Pune", defaultAddress: "FC Road, Pune, Maharashtra" },
];

export const DIETS: ReadonlyArray<{
  value: Diet;
  label: string;
  description: string;
  dotClass: string;
}> = [
  {
    value: "veg",
    label: "Veg",
    description: "Vegetarian dishes only",
    dotClass: "bg-emerald-600",
  },
  {
    value: "jain",
    label: "Jain",
    description: "Veg + Jain-friendly only",
    dotClass: "bg-lime-600",
  },
  {
    value: "eggetarian",
    label: "Eggetarian",
    description: "Veg + egg dishes",
    dotClass: "bg-amber-500",
  },
  {
    value: "nonveg",
    label: "Non-Veg",
    description: "All dishes allowed",
    dotClass: "bg-rose-600",
  },
];

export const ALLERGENS: ReadonlyArray<{ value: Allergen; label: string }> = [
  { value: "dairy", label: "Dairy" },
  { value: "egg", label: "Egg" },
  { value: "gluten", label: "Gluten" },
  { value: "peanut", label: "Peanut" },
  { value: "shellfish", label: "Shellfish" },
  { value: "soy", label: "Soy" },
  { value: "tree_nut", label: "Tree Nut" },
];

export const ORDER_LIFECYCLE: ReadonlyArray<{
  status: OrderStage;
  label: string;
  shortLabel: string;
}> = [
  { status: "PLACED", label: "Placed", shortLabel: "Placed" },
  { status: "ACCEPTED", label: "Accepted", shortLabel: "Accepted" },
  { status: "PREPARING", label: "Preparing", shortLabel: "Cooking" },
  { status: "OUT_FOR_DELIVERY", label: "Out for Delivery", shortLabel: "On way" },
  { status: "DELIVERED", label: "Delivered", shortLabel: "Delivered" },
];

export const STARTER_PROMPTS: ReadonlyArray<{
  text: string;
  tag: string;
  lang: "EN" | "HI";
}> = [
  {
    text: "order something spicy under 300 in 30 min, no peanuts",
    tag: "Budget + ETA + Safety",
    lang: "EN",
  },
  {
    text: "mujhe light jain lunch chahiye",
    tag: "Hinglish + Jain",
    lang: "HI",
  },
  {
    text: "a dessert under 150",
    tag: "All-in budget",
    lang: "EN",
  },
  {
    text: "ek family feast order karo above 2000",
    tag: "High-value double confirm",
    lang: "HI",
  },
];

export const HIGH_VALUE_THRESHOLD = 2000;
