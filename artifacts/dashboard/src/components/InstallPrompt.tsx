import { useState, useEffect } from "react";
import { X, Download, Share } from "lucide-react";
import { Button } from "@/components/ui/button";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

function useIsIOS() {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) && !(window as unknown as { MSStream?: unknown }).MSStream;
}

function useIsStandalone() {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    (navigator as unknown as { standalone?: boolean }).standalone === true
  );
}

export default function InstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<BeforeInstallPromptEvent | null>(null);
  const [showAndroidPrompt, setShowAndroidPrompt] = useState(false);
  const [showIOSGuide, setShowIOSGuide] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  const isIOS = useIsIOS();
  const isStandalone = useIsStandalone();

  useEffect(() => {
    if (isStandalone) return;
    if (sessionStorage.getItem("pwa-prompt-dismissed")) return;

    const handler = (e: Event) => {
      e.preventDefault();
      setDeferredPrompt(e as BeforeInstallPromptEvent);
      setShowAndroidPrompt(true);
    };

    window.addEventListener("beforeinstallprompt", handler);

    if (isIOS) {
      const timer = setTimeout(() => {
        if (!sessionStorage.getItem("pwa-prompt-dismissed")) {
          setShowIOSGuide(true);
        }
      }, 3000);
      return () => {
        clearTimeout(timer);
        window.removeEventListener("beforeinstallprompt", handler);
      };
    }

    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, [isIOS, isStandalone]);

  const handleDismiss = () => {
    sessionStorage.setItem("pwa-prompt-dismissed", "1");
    setDismissed(true);
    setShowAndroidPrompt(false);
    setShowIOSGuide(false);
  };

  const handleInstallAndroid = async () => {
    if (!deferredPrompt) return;
    await deferredPrompt.prompt();
    const { outcome } = await deferredPrompt.userChoice;
    if (outcome === "accepted") {
      setShowAndroidPrompt(false);
      setDeferredPrompt(null);
    }
  };

  if (dismissed || isStandalone) return null;

  if (showAndroidPrompt) {
    return (
      <div className="fixed bottom-4 left-4 right-4 z-50 md:left-auto md:right-4 md:w-96">
        <div className="rounded-xl border border-amber-500/30 bg-[#0D1117] shadow-2xl p-4">
          <div className="flex items-start gap-3">
            <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center">
              <span className="text-amber-400 font-black text-xs leading-none">XAU</span>
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-white">Install XAU Master Bot</p>
              <p className="text-xs text-gray-400 mt-0.5 leading-relaxed">
                Add to your home screen for instant access — works like a native app.
              </p>
              <div className="flex gap-2 mt-3">
                <Button
                  size="sm"
                  className="h-7 px-3 text-xs bg-amber-500 hover:bg-amber-400 text-black font-semibold"
                  onClick={handleInstallAndroid}
                >
                  <Download className="w-3 h-3 mr-1" />
                  Add to Home Screen
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 px-3 text-xs text-gray-400 hover:text-white"
                  onClick={handleDismiss}
                >
                  Not now
                </Button>
              </div>
            </div>
            <button
              onClick={handleDismiss}
              className="flex-shrink-0 p-1 text-gray-500 hover:text-gray-300 transition-colors"
              aria-label="Dismiss"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (showIOSGuide) {
    return (
      <div className="fixed bottom-4 left-4 right-4 z-50">
        <div className="rounded-xl border border-amber-500/30 bg-[#0D1117] shadow-2xl p-4">
          <div className="flex items-start gap-3">
            <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center">
              <span className="text-amber-400 font-black text-xs leading-none">XAU</span>
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-white">Install XAU Master Bot</p>
              <p className="text-xs text-gray-400 mt-1 leading-relaxed">
                Tap{" "}
                <Share className="inline w-3 h-3 mx-0.5 align-middle text-blue-400" />
                {" "}in Safari, then{" "}
                <strong className="text-gray-200">"Add to Home Screen"</strong>
                {" "}to install.
              </p>
              <div className="flex items-center gap-1.5 mt-2.5 bg-white/5 rounded-lg px-2.5 py-1.5">
                <div className="flex gap-1 items-center">
                  <div className="w-4 h-4 rounded-sm bg-blue-500/30 flex items-center justify-center">
                    <Share className="w-2.5 h-2.5 text-blue-400" />
                  </div>
                  <span className="text-gray-500 text-xs">→</span>
                  <span className="text-gray-300 text-xs font-medium">Add to Home Screen</span>
                  <span className="text-gray-500 text-xs">→</span>
                  <span className="text-gray-300 text-xs font-medium">Add</span>
                </div>
              </div>
            </div>
            <button
              onClick={handleDismiss}
              className="flex-shrink-0 p-1 text-gray-500 hover:text-gray-300 transition-colors"
              aria-label="Dismiss"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    );
  }

  return null;
}
