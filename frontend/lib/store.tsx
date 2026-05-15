"use client";
import { createContext, useContext, useReducer, ReactNode } from "react";
import { Mode, QueryResponse } from "./api";

export interface TurnRecord {
  id: string;
  question: string;
  response: QueryResponse;
  timestamp: Date;
}

export interface SessionInfo {
  session_id: string;
  mode: Mode;
  database_type: string;
  database_name: string;
  table_count: number;
  turn_limit: number;
  turns_remaining: number;
  warn: boolean;
}

export type AppScreen = "mode_select" | "db_connect" | "chat";

interface AppState {
  screen: AppScreen;
  mode: Mode | null;
  session: SessionInfo | null;
  turns: TurnRecord[];
  isLoading: boolean;
  error: string | null;
  pendingReview: (QueryResponse & { question: string }) | null;
  pendingQuestion: string | null;
}

type Action =
  | { type: "SELECT_MODE"; mode: Mode }
  | { type: "SESSION_STARTED"; session: SessionInfo }
  | { type: "SET_LOADING"; loading: boolean }
  | { type: "SET_ERROR"; error: string | null }
  | { type: "ADD_TURN"; turn: TurnRecord }
  | { type: "SET_PENDING_REVIEW"; response: (QueryResponse & { question: string }) | null }
  | { type: "SET_PENDING_QUESTION"; question: string | null }
  | { type: "UPDATE_SESSION"; turns_remaining: number; warn: boolean }
  | { type: "RESET" };

const initialState: AppState = {
  screen: "mode_select",
  mode: null,
  session: null,
  turns: [],
  isLoading: false,
  error: null,
  pendingReview: null,
  pendingQuestion: null,
};

function reducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case "SELECT_MODE":
      return { ...state, mode: action.mode, screen: "db_connect" };
    case "SESSION_STARTED":
      return { ...state, session: action.session, screen: "chat", turns: [], error: null };
    case "SET_LOADING":
      return { ...state, isLoading: action.loading };
    case "SET_ERROR":
      return { ...state, error: action.error, isLoading: action.error ? false : state.isLoading };
    case "ADD_TURN":
      return { ...state, turns: [...state.turns, action.turn], isLoading: false, pendingReview: null, pendingQuestion: null };
    case "SET_PENDING_REVIEW":
      return { ...state, pendingReview: action.response, isLoading: false, pendingQuestion: null };
    case "SET_PENDING_QUESTION":
      return { ...state, pendingQuestion: action.question };
    case "UPDATE_SESSION":
      if (!state.session) return state;
      return { ...state, session: { ...state.session, turns_remaining: action.turns_remaining, warn: action.warn } };
    case "RESET":
      return initialState;
    default:
      return state;
  }
}

const AppContext = createContext<{ state: AppState; dispatch: React.Dispatch<Action> } | null>(null);

export function AppProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  return <AppContext.Provider value={{ state, dispatch }}>{children}</AppContext.Provider>;
}

export function useAppState() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useAppState must be used within AppProvider");
  return ctx;
}
