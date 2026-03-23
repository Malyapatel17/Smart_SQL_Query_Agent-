"use client";

import { AppProvider, useAppState } from "@/lib/store";
import ModeSelectScreen from "@/components/ModeSelectScreen";
import DbConnectScreen from "@/components/DbConnectScreen";
import ChatLayout from "@/components/ChatLayout";

function AppShell() {
  const { state } = useAppState();
  return (
    <div className="h-screen w-screen overflow-hidden" style={{ background: "var(--bg-deep)" }}>
      {state.screen === "mode_select" && <ModeSelectScreen />}
      {state.screen === "db_connect"  && <DbConnectScreen />}
      {state.screen === "chat"        && <ChatLayout />}
    </div>
  );
}

export default function Home() {
  return (
    <AppProvider>
      <AppShell />
    </AppProvider>
  );
}
