"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch } from "./api";

type State<T> = { data?: T; error?: string };

export function useApi<T>(path: string) {
  const [state, setState] = useState<State<T>>({});
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let current = true;
    apiFetch<T>(path).then(
      (data) => current && setState({ data }),
      (e: Error) => current && setState({ error: e.message }),
    );
    return () => {
      current = false;
    };
  }, [path, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { ...state, loading: !state.data && !state.error, reload };
}
