export type PaymentStatus =
  | "CREATED"
  | "CUSTOMER_VERIFIED"
  | "BALANCE_CONFIRMED"
  | "PENDING_CONFIRMATION"
  | "COMPLETED"
  | "REJECTED"
  | "FAILED";

export interface Merchant {
  merchant_id: string;
  name: string;
  email: string | null;
  payout_address: string;
}

export interface GatewayConfig {
  currency: string;
  wallet_backend: "bitcoin" | "mock";
  faucet_enabled: boolean;
  signup_enabled: boolean;
  required_confirmations: number;
}

export interface Customer {
  customer_id: string;
  name: string;
  email: string;
  active: boolean;
  created_at: string;
  balance: number | null;
}

export interface Payment {
  payment_id: string;
  merchant_id: string;
  customer_id: string;
  amount: number;
  currency: string;
  description: string;
  tx_id: string | null;
  status: PaymentStatus;
  created_at: string;
  issued_at: string;
  failure_code?: string | null;
  error?: { code: string; message: string };
}

export interface ApiError {
  code: string;
  message: string;
}
