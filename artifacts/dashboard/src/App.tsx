import { Switch, Route, Router as WouterRouter } from "wouter";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/toaster";
import { TooltipProvider } from "@/components/ui/tooltip";
import Dashboard from "@/components/Dashboard";
import NotFound from "@/pages/not-found";
import InstallPrompt from "@/components/InstallPrompt";
import ErrorBoundary, { clearCorruptedStorage } from "@/components/ErrorBoundary";
import { BotDataProvider } from "@/store/BotDataProvider";

// Clear any corrupted sessionStorage/localStorage UI state left over from
// a previous crash before the first render happens.
clearCorruptedStorage();

const queryClient = new QueryClient();

function Router() {
  return (
    <Switch>
      <Route path="/" component={Dashboard} />
      <Route component={NotFound} />
    </Switch>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        {/*
          BotDataProvider: sets up all polling once at the app root.
          It never re-renders (uses store.getState() directly, not the hook).
          Wrapping at this level means polling is never affected by route changes.
        */}
        <BotDataProvider>
          {/*
            Top-level ErrorBoundary: last-resort catch.
            Module-level ErrorBoundaries (in Dashboard.tsx) handle individual
            panel crashes. This one only fires if Dashboard itself crashes.
          */}
          <ErrorBoundary label="Dashboard">
            <WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, "")}>
              <Router />
            </WouterRouter>
          </ErrorBoundary>
          <Toaster />
          <InstallPrompt />
        </BotDataProvider>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

export default App;
