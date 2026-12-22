export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";

export type Allergen =
  | "dairy"
  | "egg"
  | "gluten"
  | "peanut"
  | "shellfish"
  | "soy"
  | "tree_nut";

export type City =
  | "Bengaluru"
  | "Chennai"
  | "Delhi"
  | "Hyderabad"
  | "Mumbai"
  | "Pune";

export type VoiceLang = "en-IN" | "hi-IN";

export type OrderStage =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED";

export type OrderStatus = OrderStage | "CANCELLED";

export interface UserProfile {
  id: string;
  email: string | null;
  name: string;
  diet: Diet;
  allergens: string[];
  city: City | string;
  address: string;
  lat: number;
  lng: number;
  default_budget: number;
  is_eval: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface AuthResponse {
  token: string;
  user: UserProfile;
}

export interface SignupPayload {
  email: string;
  password: string;
  name: string;
  diet: Diet;
  allergens: string[];
  city: City | string;
  address?: string;
  default_budget: number;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface ProfileUpdatePayload {
  name?: string;
  diet?: Diet;
  allergens?: string[];
  city?: City | string;
  address?: string;
  default_budget?: number;
}

export interface PublicRestaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  description_flagged: boolean;
  description_flags: string[];
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km?: number;
  eta_minutes?: number;
}

export interface CartItem {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
  notes: string;
}

export interface CartState {
  empty: boolean;
  restaurant: PublicRestaurant | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes: number;
  distance_km: number;
  delivery_address: string;
  default_budget: number;
  over_budget: boolean;
  over_budget_by: number;
  budget_warning: string | null;
  requires_high_value_confirm: boolean;
  guardrail_warnings: string[];
}

export interface OrderPreview {
  confirmation_id: string;
  expires_at: string;
  ttl_seconds: number;
  cart_hash: string;
  restaurant: PublicRestaurant;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes: number;
  distance_km: number;
  delivery_address: string;
  default_budget: number;
  over_budget: boolean;
  over_budget_by: number;
  budget_warning: string | null;
  requires_high_value_confirm: boolean;
  high_value_threshold: number;
  high_value_warning: string | null;
}

export interface PendingConfirmation {
  confirmation_id: string;
  total: number;
  requires_high_value_confirm: boolean;
  awaiting_second_confirm: boolean;
}

export interface OrderTimelineStep {
  status: OrderStatus;
  completed: boolean;
  current: boolean;
}

export interface OrderItemSummary {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  notes: string;
}

export interface OrderRecord {
  order_id: string;
  restaurant_id: string;
  restaurant_name: string;
  confirmation_id: string;
  status: OrderStatus;
  status_step: number;
  can_cancel: boolean;
  timeline: OrderTimelineStep[];
  delivery_address: string;
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  eta_minutes: number;
  distance_km: number | null;
  high_value_confirmed: boolean;
  cancel_reason: string | null;
  placed_at: string | null;
  cancelled_at: string | null;
  items: OrderItemSummary[];
}

export interface OrdersResponse {
  count: number;
  orders: OrderRecord[];
}

export interface ToolTraceEntry {
  id: string;
  name: string;
  args: Record<string, unknown>;
  result?: Record<string, unknown>;
  is_error?: boolean;
  blocked_by_gate?: boolean;
  duration_ms?: number;
  status: "pending" | "ok" | "error" | "blocked";
}

export interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_calls: ToolTraceEntry[];
  preview?: OrderPreview | null;
  placed_order?: OrderRecord | null;
  created_at?: string | null;
  streaming?: boolean;
  telemetry?: {
    latency_ms?: number;
    input_tokens?: number;
    output_tokens?: number;
    estimated_cost_usd?: number;
    model?: string;
  };
}

export interface HistoryMessageRecord {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  tool_calls: Array<{
    name: string;
    args?: Record<string, unknown>;
    is_error?: boolean;
    blocked_by_gate?: boolean;
    duration_ms?: number;
  }>;
  metadata: Record<string, unknown>;
  created_at: string | null;
}

export interface ChatHistoryResponse {
  session_id: string;
  title: string;
  pending_confirmation: PendingConfirmation | null;
  messages: HistoryMessageRecord[];
}

export interface SseToolCallEvent {
  name: string;
  args: Record<string, unknown>;
}

export interface SseToolResultEvent {
  name: string;
  args: Record<string, unknown>;
  result: Record<string, unknown>;
  is_error: boolean;
  blocked_by_gate: boolean;
  duration_ms: number;
}

export interface SseAssistantMessageEvent {
  session_id: string;
  content: string;
  pending_confirmation: PendingConfirmation | null;
  preview: OrderPreview | null;
  placed_order: OrderRecord | null;
}

export interface SseDoneEvent {
  session_id: string;
  reply: string;
  tool_calls: SseToolResultEvent[];
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  cart: CartState;
  preview: OrderPreview | null;
  placed_order: OrderRecord | null;
  model: string;
  pending_confirmation: PendingConfirmation | null;
}

export interface SseErrorEvent {
  code: string;
  message: string;
}

export type ChatSseHandlers = {
  onToolCall?: (payload: SseToolCallEvent) => void;
  onToolResult?: (payload: SseToolResultEvent) => void;
  onCartUpdate?: (payload: CartState) => void;
  onAssistantMessage?: (payload: SseAssistantMessageEvent) => void;
  onDone?: (payload: SseDoneEvent) => void;
  onError?: (payload: SseErrorEvent) => void;
};

export interface RestaurantsResponse {
  city: string;
  count: number;
  restaurants: PublicRestaurant[];
}

export interface GroupMenuDish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
}

export interface GroupOrderItem {
  id: number;
  member_name: string;
  diet: Diet;
  allergens: string[];
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  dish_allergens: string[];
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
  created_at: string | null;
}

export interface GroupMemberSplit {
  member_name: string;
  diet: Diet;
  allergens: string[];
  items: GroupOrderItem[];
  item_count: number;
  subtotal: number;
  delivery_share: number;
  tax_share: number;
  total: number;
}

export interface GroupOrderSummary {
  code: string;
  share_path: string;
  status: "OPEN" | "PLACED" | "CANCELLED";
  is_expired: boolean;
  expires_at: string | null;
  created_at: string | null;
  order_id: string | null;
  order_status: string | null;
  host_user_id: string;
  host_name: string;
  is_host: boolean;
  restaurant: PublicRestaurant;
  menu: GroupMenuDish[];
  items: GroupOrderItem[];
  members: GroupMemberSplit[];
  item_count: number;
  member_count: number;
  subtotal: number;
  delivery_fee: number;
  taxes: number;
  total: number;
  delivery_fee_rate: number;
  tax_rate: number;
  high_value_threshold: number;
  requires_high_value_confirm: boolean;
}

export interface PlaceGroupOrderResponse {
  group: GroupOrderSummary;
  order: OrderRecord;
}
