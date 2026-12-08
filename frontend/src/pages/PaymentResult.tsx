import { AppShell } from "@/components/shells/AppShell";
import { PaymentResultView } from "@/components/billing/PaymentResultView";

/** /payment/result: the return URL given to the gateway (MPGS_RETURN_URL). Signed-in buyers only. */
export default function PaymentResult() {
  return (
    <AppShell>
      <PaymentResultView />
    </AppShell>
  );
}
