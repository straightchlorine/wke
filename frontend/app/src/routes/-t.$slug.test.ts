import { describe, expect, it } from "vitest";
import { Route } from "./t.$slug";

function validate(search: Record<string, unknown>) {
  const validateSearch = Route.options.validateSearch;
  if (typeof validateSearch !== "function") {
    throw new Error("the dossier route has no validateSearch");
  }
  return validateSearch(search);
}

describe("the dossier route's search", () => {
  it("leaves the budget unset when the address has none, so the stored one applies", () => {
    expect(validate({})).toEqual({ budget: undefined });
  });

  it.each([
    [2000, 2000],
    ["32000", 32000],
    ["2k", 2000],
    ["junk", 8000],
  ])("reads ?budget=%j as %j, so a shared link keeps working", (raw, expected) => {
    expect(validate({ budget: raw })).toEqual({ budget: expected });
  });
});
