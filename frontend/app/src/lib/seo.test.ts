import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { renderHook } from "@testing-library/react";
import type { DossierView } from "../api/dossier";
import { loadDossier } from "../test/fixtures";
import {
  ABOUT_DESCRIPTION,
  aboutJsonLd,
  clipDescription,
  dossierDescription,
  dossierJsonLd,
  dossierRobots,
  hasServerHead,
  homeJsonLd,
  SITE_URL,
  useSeo,
  WEBSITE_JSON_LD,
  type SeoInput,
} from "./seo";

// The examples of clipDescription, dossierDescription and dossierJsonLd below are pinned by the same
// values in backend/api/tests/api/test_seo.py, which checks the page the server sends. Change both.
const base = loadDossier();

function dossier(description: string | undefined, lead: string, rev = 42): DossierView {
  const seed = base.citations.find((c) => c.role === "seed") ?? base.citations[0];
  const leadChunkId = base.sections[0]?.chunk_ids[0];
  if (!seed || leadChunkId == null) {
    throw new Error("fixture has no seed citation or lead chunk");
  }
  return {
    ...base,
    topic: { ...base.topic, description },
    citations: [{ ...seed, pin: { ...seed.pin, rev_id: rev } }],
    chunks: base.chunks.map((c) => (c.id === leadChunkId ? { ...c, text: lead } : c)),
  };
}

describe("clipDescription", () => {
  it("leaves a short text alone", () => {
    expect(clipDescription("A short one.")).toBe("A short one.");
  });

  it("cuts on a word boundary within the limit", () => {
    const clipped = clipDescription("word ".repeat(60));
    expect(clipped.length).toBeLessThanOrEqual(155);
    expect(clipped.endsWith("word...")).toBe(true);
  });
});

describe("dossierDescription", () => {
  it("prefers the Wikipedia short description", () => {
    expect(dossierDescription(dossier("English mathematician", "Lead sentence. More."))).toBe(
      "English mathematician",
    );
  });

  it("falls back to the first lead sentence", () => {
    expect(dossierDescription(dossier(undefined, "Lead sentence. More."))).toBe("Lead sentence.");
  });

  it("falls back to the pinned revision", () => {
    expect(dossierDescription(dossier(undefined, "no sentence end here"))).toBe(
      "Cited to Wikipedia revision 42.",
    );
  });
});

describe("dossierDescription revision fallback", () => {
  it("uses the first citation when none is the seed", () => {
    const d = dossier(undefined, "no sentence end here", 77);
    const first = d.citations[0];
    if (!first) throw new Error("fixture has no citation");
    d.citations = [{ ...first, role: "related" }];
    expect(dossierDescription(d)).toBe("Cited to Wikipedia revision 77.");
  });
});

describe("dossierJsonLd", () => {
  it("builds an Article on the pinned revision and a three-step breadcrumb", () => {
    const d = dossier("Short", "Lead.", 42);
    expect(dossierJsonLd(d, "/t/ada", "Ada", "Short")).toMatchObject({
      "@graph": [
        {
          "@type": "Article",
          url: "https://wke.piotrkrzysztof.dev/t/ada",
          isBasedOn: d.citations[0]?.pin.permalink,
        },
        {
          "@type": "BreadcrumbList",
          itemListElement: [{ name: "Home" }, { name: "Dossiers" }, { name: "Ada" }],
        },
      ],
    });
  });
});

const meta = (attr: string, key: string) =>
  document.head.querySelector(`meta[${attr}="${key}"]`)?.getAttribute("content") ?? null;
const canonical = () => document.head.querySelector('link[rel="canonical"]');

describe("useSeo", () => {
  it("drops the article-only tags when the next page does not set them", () => {
    const article: SeoInput = {
      title: "Ada",
      path: "/t/ada",
      type: "article",
      modified: "2026-01-01T00:00:00Z",
    };
    const { rerender } = renderHook((props) => useSeo(props), { initialProps: article });
    expect(meta("property", "article:modified_time")).toBe("2026-01-01T00:00:00Z");
    expect(meta("property", "og:url")).toBe("https://wke.piotrkrzysztof.dev/t/ada");
    rerender({ title: "Home", path: "/", type: "website", modified: undefined });
    expect(meta("property", "article:modified_time")).toBeNull();
    expect(meta("property", "og:url")).toBe("https://wke.piotrkrzysztof.dev/");
  });

  it("gives a noindex page no canonical and removes its tags on unmount", () => {
    const noindex = renderHook(() => useSeo({ title: "x", path: "/x", robots: "noindex" }));
    expect(canonical()).toBeNull();
    expect(meta("name", "robots")).toBe("noindex");
    noindex.unmount();
    const indexed = renderHook(() => useSeo({ title: "y", path: "/y" }));
    expect(canonical()?.getAttribute("href")).toBe("https://wke.piotrkrzysztof.dev/y");
    indexed.unmount();
    expect(canonical()).toBeNull();
    expect(meta("property", "og:url")).toBeNull();
  });

  it("writes the page JSON-LD and removes it on unmount", () => {
    const { unmount } = renderHook(() => useSeo({ title: "x", path: "/x", jsonLd: { a: 1 } }));
    expect(document.getElementById("ld-page")?.textContent).toBe('{"a":1}');
    unmount();
    expect(document.getElementById("ld-page")).toBeNull();
  });
});

describe("dossierRobots", () => {
  it.each([
    ["resolving", "index,follow"],
    ["building", "index,follow"],
    ["built", "index,follow"],
    ["unbuilt", "noindex,follow"],
    ["error", "noindex,follow"],
  ] as const)("the %s phase is %s", (phase, expected) => {
    expect(dossierRobots(phase)).toBe(expected);
  });
});

function serverHead() {
  const robots = document.createElement("meta");
  robots.setAttribute("name", "robots");
  robots.setAttribute("content", "index,follow");
  const title = document.createElement("title");
  title.textContent = "Ada - WKE";
  const ld = document.createElement("script");
  ld.type = "application/ld+json";
  ld.id = "ld-page";
  ld.textContent = '{"server":true}';
  document.head.append(robots, title, ld);
  document.title = "Ada - WKE";
}

function clearServerHead() {
  document.head
    .querySelectorAll(
      'meta[name="robots"], meta[property="og:url"], meta[property="article:modified_time"], link[rel="canonical"], title, script#ld-page',
    )
    .forEach((el) => {
      el.remove();
    });
}

describe("a head the server sent", () => {
  beforeEach(clearServerHead);
  afterEach(clearServerHead);

  it("is told apart by its robots tag", () => {
    expect(hasServerHead()).toBe(false);
    serverHead();
    expect(hasServerHead()).toBe(true);
  });

  it("is left alone while the page holds, and replaced once it stops", () => {
    serverHead();
    const props: SeoInput = { title: "Ada", path: "/t/Ada", jsonLd: { a: 1 } };
    const held: SeoInput = { ...props, title: "Resolving", robots: "noindex", hold: true };
    const { rerender } = renderHook((p: SeoInput) => useSeo(p), {
      initialProps: held,
    });
    expect(document.title).toBe("Ada - WKE");
    expect(meta("name", "robots")).toBe("index,follow");
    expect(canonical()).toBeNull();
    expect(document.getElementById("ld-page")?.textContent).toBe('{"server":true}');

    rerender({ ...props, hold: false });
    expect(document.title).toBe("Ada - WKE");
    expect(canonical()?.getAttribute("href")).toBe(`${SITE_URL}/t/Ada`);
    expect(document.querySelectorAll("script#ld-page")).toHaveLength(1);
    expect(document.getElementById("ld-page")?.textContent).toBe('{"a":1}');
  });

  it("drops the server's canonical and JSON-LD when the page settles as noindex", () => {
    serverHead();
    const link = document.createElement("link");
    link.rel = "canonical";
    link.href = `${SITE_URL}/t/Ada`;
    const url = document.createElement("meta");
    url.setAttribute("property", "og:url");
    url.content = `${SITE_URL}/t/Ada`;
    const modified = document.createElement("meta");
    modified.setAttribute("property", "article:modified_time");
    modified.content = "2026-01-01T00:00:00Z";
    document.head.append(link, url, modified);
    const held: SeoInput = { title: "Ada", path: "/t/Ada", robots: "noindex", hold: true };
    const { rerender } = renderHook((p: SeoInput) => useSeo(p), {
      initialProps: held,
    });
    expect(canonical()).not.toBeNull();
    expect(document.getElementById("ld-page")?.textContent).toBe('{"server":true}');

    rerender({ ...held, hold: false });
    expect(meta("name", "robots")).toBe("noindex");
    expect(canonical()).toBeNull();
    expect(meta("property", "og:url")).toBeNull();
    expect(meta("property", "article:modified_time")).toBeNull();
    expect(document.getElementById("ld-page")).toBeNull();
  });
});

describe("site JSON-LD", () => {
  it("describes the WebSite once, with the search action, and the home page only refers to it", () => {
    expect(homeJsonLd()).toMatchObject({
      "@type": "WebPage",
      isPartOf: { "@id": WEBSITE_JSON_LD["@id"] },
    });
    expect(WEBSITE_JSON_LD.potentialAction["@type"]).toBe("SearchAction");
  });

  it("names the author in full as the site's author and publisher", () => {
    const author = {
      "@type": "Person",
      "@id": "https://piotrkrzysztof.dev/#piotr",
      name: "Piotr Krzysztof Lis",
      alternateName: "Piotr Krzysztof",
      url: "https://piotrkrzysztof.dev",
      sameAs: [
        "https://github.com/straightchlorine",
        "https://codeberg.org/piotrkrzysztof",
        "https://pypi.org/user/straightchlorine",
        "https://hub.docker.com/u/straightchlorine",
        "https://www.linkedin.com/in/straightchlorine",
      ],
    };
    expect(WEBSITE_JSON_LD.author).toEqual(author);
    expect(WEBSITE_JSON_LD.publisher).toEqual(author);
    expect(JSON.stringify(WEBSITE_JSON_LD)).not.toContain("#jakub");
  });
});

describe("aboutJsonLd", () => {
  it("is an AboutPage of the site, by the author, mentioning the three 2025 contributors", () => {
    const ld: unknown = JSON.parse(JSON.stringify(aboutJsonLd()));
    expect(ld).toEqual({
      "@context": "https://schema.org",
      "@type": "AboutPage",
      "@id": "https://wke.piotrkrzysztof.dev/about#webpage",
      url: "https://wke.piotrkrzysztof.dev/about",
      name: "About",
      description:
        "Who built WKE: a 2025 university project by four people, rewritten in 2026 by Piotr Krzysztof Lis. Licences and credits.",
      isPartOf: { "@id": WEBSITE_JSON_LD["@id"] },
      author: { "@id": "https://piotrkrzysztof.dev/#piotr" },
      mentions: [
        {
          "@type": "Person",
          name: "Wiktor Jarosi\u0144ski",
          url: "https://github.com/wiktorjarosinski",
          sameAs: [
            "https://github.com/wiktorjarosinski",
            "https://www.linkedin.com/in/wiktor-jarosi%C5%84ski-719885244/",
          ],
        },
        {
          "@type": "Person",
          name: "Daniel Ka\u0142mucki",
          url: "https://github.com/Mastermod1",
          sameAs: ["https://github.com/Mastermod1", "https://www.linkedin.com/in/danielkalmucki/"],
        },
        {
          "@type": "Person",
          "@id": "https://piotrkrzysztof.dev/#jakub",
          name: "Jakub Kucharski",
          url: "https://github.com/kubson2002k",
          sameAs: [
            "https://github.com/kubson2002k",
            "https://www.linkedin.com/in/jakub-kucharski-360811305/",
          ],
        },
      ],
    });
  });

  it("keeps the description within the meta limit", () => {
    expect(ABOUT_DESCRIPTION.length).toBeLessThanOrEqual(155);
  });
});
