import { useCallback } from "react";
import { useNavigate } from "@tanstack/react-router";

/** Returns a function that opens the dossier route for a slug; the page uses the stored budget. */
export function useOpenDossier(): (slug: string) => void {
  const navigate = useNavigate();
  return useCallback((slug) => void navigate({ to: "/t/$slug", params: { slug } }), [navigate]);
}
