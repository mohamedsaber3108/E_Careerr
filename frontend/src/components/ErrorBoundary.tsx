import React, { Component, ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { AlertTriangle, RefreshCw, Home } from "lucide-react";
import { captureError } from "@/lib/error-tracking";
import { reportStepError } from "@/lib/struggle";
import { errorPageDir, errorPageText, getErrorPageLang } from "@/lib/error-pages";
import i18n from "@/i18n/i18n";

// Labels of the development-only details (the page texts come from errorPageText).
const tr = (key: string, def: string): string => i18n.t(key, { defaultValue: def });

interface Props {
  children: ReactNode;
  fallback?: ReactNode;
  onError?: (error: Error, errorInfo: React.ErrorInfo) => void;
}

interface State {
  hasError: boolean;
  error: Error | null;
  errorInfo: React.ErrorInfo | null;
}

export class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props);
    this.state = {
      hasError: false,
      error: null,
      errorInfo: null,
    };
  }

  static getDerivedStateFromError(error: Error): Partial<State> {
    return {
      hasError: true,
      error,
    };
  }

  componentDidCatch(error: Error, errorInfo: React.ErrorInfo) {
    console.error("ErrorBoundary caught an error:", error, errorInfo);

    this.setState({
      error,
      errorInfo,
    });

    // Call optional error handler
    if (this.props.onError) {
      this.props.onError(error, errorInfo);
    }

    // No-op unless VITE_SENTRY_DSN is set; the message and stack are scrubbed.
    captureError(error);

    // Spec 11 R5: tell Rashid a screen failed (only when it is on for this person; one report per page).
    try {
      reportStepError("boundary");
    } catch {
      // reporting must never make the failure worse
    }
  }

  handleReset = () => {
    this.setState({
      hasError: false,
      error: null,
      errorInfo: null,
    });
  };

  render() {
    if (this.state.hasError) {
      // Custom fallback UI
      if (this.props.fallback) {
        return this.props.fallback;
      }

      // Default error UI (English or Arabic; this boundary sits outside the theme and i18n providers)
      const lang = getErrorPageLang();
      const t = errorPageText(lang);
      return (
        <div dir={errorPageDir(lang)} lang={lang} role="alert" className="min-h-screen flex items-center justify-center p-4 bg-background">
          <Card className="max-w-2xl w-full p-8">
            <div className="flex flex-col items-center text-center">
              <div className="mb-6 p-4 bg-destructive/10 rounded-full">
                <AlertTriangle className="h-12 w-12 text-destructive" />
              </div>

              <h1 className="text-2xl font-bold mb-2">{t.errorTitle}</h1>
              <p className="text-muted-foreground mb-6 max-w-md">{t.errorBody}</p>

              {/* Error details in development */}
              {process.env.NODE_ENV === 'development' && this.state.error && (
                <details className="w-full mb-6 text-start">
                  <summary className="cursor-pointer text-sm font-medium text-muted-foreground hover:text-foreground mb-2">
                    {t.devDetails}
                  </summary>
                  <Card className="p-4 bg-muted/50">
                    <div className="text-xs space-y-2">
                      <div>
                        <strong className="text-destructive">{tr("errorBoundary.errorLabel", "Error:")}</strong>
                        <pre className="mt-1 overflow-auto whitespace-pre-wrap break-words">
                          {this.state.error.message}
                        </pre>
                      </div>
                      {this.state.error.stack && (
                        <div>
                          <strong className="text-destructive">{tr("errorBoundary.stack", "Stack Trace:")}</strong>
                          <pre className="mt-1 overflow-auto whitespace-pre-wrap break-words text-[10px]">
                            {this.state.error.stack}
                          </pre>
                        </div>
                      )}
                      {this.state.errorInfo && (
                        <div>
                          <strong className="text-destructive">{tr("errorBoundary.componentStack", "Component Stack:")}</strong>
                          <pre className="mt-1 overflow-auto whitespace-pre-wrap break-words text-[10px]">
                            {this.state.errorInfo.componentStack}
                          </pre>
                        </div>
                      )}
                    </div>
                  </Card>
                </details>
              )}

              {/* Action buttons */}
              <div className="flex flex-col sm:flex-row gap-3">
                <Button onClick={this.handleReset} variant="default">
                  <RefreshCw className="me-2 h-4 w-4" />
                  {t.tryAgain}
                </Button>
                <Button onClick={() => window.location.href = '/'} variant="outline">
                  <Home className="me-2 h-4 w-4" />
                  {t.goHome}
                </Button>
              </div>

              {/* Support info */}
              <p className="mt-8 text-xs text-muted-foreground">
                {t.support}
              </p>
            </div>
          </Card>
        </div>
      );
    }

    return this.props.children;
  }
}

// Page-level error boundary with smaller fallback
function PageErrorFallback() {
  const lang = getErrorPageLang();
  const t = errorPageText(lang);
  return (
        <div dir={errorPageDir(lang)} lang={lang} role="alert" className="flex flex-col items-center justify-center py-20 text-center animate-fade-in">
          <div className="mb-4 p-3 bg-destructive/10 rounded-full">
            <AlertTriangle className="h-10 w-10 text-destructive" />
          </div>
          <h3 className="text-lg font-medium mb-1">{t.pageErrorTitle}</h3>
          <p className="text-sm text-muted-foreground max-w-sm mb-4">{t.pageErrorBody}</p>
          <div className="flex gap-3">
            <Button onClick={() => window.location.reload()} size="sm">
              <RefreshCw className="me-2 h-3 w-3" />
              {t.refresh}
            </Button>
            <Button onClick={() => window.history.back()} variant="outline" size="sm">
              {t.goBack}
            </Button>
          </div>
        </div>
  );
}

export function PageErrorBoundary({ children }: { children: ReactNode }) {
  return <ErrorBoundary fallback={<PageErrorFallback />}>{children}</ErrorBoundary>;
}

// Component-level error boundary (inline)
function ComponentErrorFallback() {
  const lang = getErrorPageLang();
  const t = errorPageText(lang);
  return (
    <Card dir={errorPageDir(lang)} lang={lang} role="alert" className="p-6 border-destructive/50">
      <div className="flex items-center gap-3">
        <AlertTriangle className="h-5 w-5 text-destructive shrink-0" />
        <div>
          <p className="text-sm font-medium">{t.componentErrorTitle}</p>
          <p className="text-xs text-muted-foreground">{t.componentErrorBody}</p>
        </div>
      </div>
    </Card>
  );
}

export function ComponentErrorBoundary({ children }: { children: ReactNode }) {
  return <ErrorBoundary fallback={<ComponentErrorFallback />}>{children}</ErrorBoundary>;
}
