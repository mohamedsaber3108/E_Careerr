import { useToast } from "@/hooks/use-toast";
import { useTheme } from "@/hooks/use-theme";
import { Toast, ToastClose, ToastDescription, ToastProvider, ToastTitle, ToastViewport } from "@/components/ui/toast";

export function Toaster() {
  const { toasts } = useToast();
  // Reading lang from the theme context re-renders the toaster on a language switch, so the swipe direction follows it.
  const { lang } = useTheme();

  return (
    <ToastProvider swipeDirection={lang === "ar" ? "left" : "right"}>
      {toasts.map(function ({ id, title, description, action, ...props }) {
        return (
          <Toast key={id} {...props}>
            <div className="grid gap-1">
              {title && <ToastTitle>{title}</ToastTitle>}
              {description && <ToastDescription>{description}</ToastDescription>}
            </div>
            {action}
            <ToastClose />
          </Toast>
        );
      })}
      <ToastViewport />
    </ToastProvider>
  );
}
