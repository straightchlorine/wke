import { describe, expect, it } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithRouter } from "../../test/renderWithRouter";
import { useOpenDossier } from "./useOpenDossier";

function Opener() {
  const open = useOpenDossier();
  return <button onClick={() => open("Mary_Magdalene")}>open</button>;
}

describe("useOpenDossier", () => {
  it("opens the dossier route of the slug with no search param", async () => {
    const { router } = renderWithRouter(<Opener />, {
      extraRoutes: ["/t/$slug"],
    });
    fireEvent.click(await screen.findByRole("button", { name: "open" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/t/Mary_Magdalene"));
    expect(router.state.location.search).toEqual({});
  });
});
