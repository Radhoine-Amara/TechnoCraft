import { createContext, useContext } from "react";

export const AuthContext = createContext({
  user: null,
  role: "operator",
  category: null,
  isSupervisor: false,
  isManager: false,
  isOperator: true,
  authLoading: false,
  signInOpen: false,
  expiredNotice: "",
  openSignIn: () => {},
  closeSignIn: () => {},
  login: async () => {},
  logout: async () => {},
});

export function useAuth() {
  return useContext(AuthContext);
}
