import { useCallback, useEffect, useMemo, useState } from "react";
import {
  authLogin,
  authLogout,
  authMe,
  clearAuthToken,
  getAuthToken,
  isAbortError,
  setUnauthorizedHandler,
} from "../api/client";
import { AuthContext } from "./useAuth";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(() => Boolean(getAuthToken()));
  const [signInOpen, setSignInOpen] = useState(false);
  const [expiredNotice, setExpiredNotice] = useState("");

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearAuthToken();
      setUser(null);
      setExpiredNotice("Your session expired. Please sign in again.");
      setSignInOpen(true);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!getAuthToken()) return;
    const controller = new AbortController();
    authMe(controller.signal, { skipUnauthorizedHandler: true })
      .then((me) => {
        if (me && me.username) {
          setUser(me);
        } else {
          clearAuthToken();
          setUser(null);
        }
        setAuthLoading(false);
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          if (err?.status === 401 || err?.status === 404) {
            clearAuthToken();
            setUser(null);
          }
          setAuthLoading(false);
        }
      });
    return () => controller.abort();
  }, []);

  const openSignIn = useCallback((notice = "") => {
    setExpiredNotice(typeof notice === "string" ? notice : "");
    setSignInOpen(true);
  }, []);

  const closeSignIn = useCallback(() => {
    setSignInOpen(false);
    setExpiredNotice("");
  }, []);

  const login = useCallback(async (username, password) => {
    const res = await authLogin(username, password);
    const nextUser = res?.user || null;
    setUser(nextUser);
    setExpiredNotice("");
    setSignInOpen(false);
    return res;
  }, []);

  const logout = useCallback(async () => {
    try {
      await authLogout();
    } finally {
      clearAuthToken();
      setUser(null);
      setExpiredNotice("");
    }
  }, []);

  const value = useMemo(() => {
    const role = user?.role || "operator";
    const category = user?.category || null;
    return {
      user,
      role,
      category,
      isSupervisor: role === "supervisor",
      isManager: role === "manager",
      isOperator: role === "operator",
      authLoading,
      signInOpen,
      expiredNotice,
      openSignIn,
      closeSignIn,
      login,
      logout,
    };
  }, [user, authLoading, signInOpen, expiredNotice, openSignIn, closeSignIn, login, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
