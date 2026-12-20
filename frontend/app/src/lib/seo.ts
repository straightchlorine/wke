import { useEffect } from "react";
import type { DossierView } from "../api/dossier";
import type { BuildPhase } from "./hooks/useDossier";
import { leadSentence } from "./lede";
import { AUTHOR, CONTRIBUTORS_2025, type Person } from "./people";

const SITE_NAME = "WKE";
/** The public origin of the site, which every canonical and share URL is rooted at. */
export const SITE_URL = "https://wke.piotrkrzysztof.dev";
const OG_IMAGE = `${SITE_URL}/og.png`;
const WEBSITE_ID = `${SITE_URL}/#website`;

/** The product pitch, used as the default meta description and in the WebSite JSON-LD. */
export const PITCH =
  "Cited context from Wikipedia for people and LLMs: pick a topic, get a dossier pinned to one revision, cut to your token budget, as Markdown, JSON or MCP.";

export interface SeoInput {
  /** Page title, before the site suffix is added. */
  title: string;
  /** Meta description; defaults to the pitch sentence. */
  description?: string;
  /** Path (with leading slash) used to build the canonical and OG URL. */
  path: string;
  /** Whether to append " - WKE" to the title. Defaults to true. */
  suffix?: boolean;
  /** Robots directive; defaults to "index,follow". A noindex page gets no canonical. */
  robots?: string;
  /** Open Graph type; defaults to "website". */
  type?: "website" | "article";
  /** ISO timestamp for article:modified_time; only meaningful for type "article". */
  modified?: string;
  /** Alt text for the share image. */
  imageAlt?: string;
  /** Structured data for this page, written to a script with id "ld-page". */
  jsonLd?: object;
  /**
   * Leaves the head as it is: a page the server sent with its own head holds it while the page
   * loads, so a placeholder title or description never replaces it.
   */
  hold?: boolean;
}

const IMAGE_ALT = "WKE: a Wikipedia topic as a cited dossier pinned to one revision";
const LD_PAGE_ID = "ld-page";
const DESCRIPTION_MAX = 155;

function upsertMeta(attr: "name" | "property", key: string, content: string) {
  let tag = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${key}"]`);
  if (!tag) {
    tag = document.createElement("meta");
    tag.setAttribute(attr, key);
    document.head.appendChild(tag);
  }
  tag.setAttribute("content", content);
}

function removeMeta(attr: "name" | "property", key: string) {
  document.head.querySelector(`meta[${attr}="${key}"]`)?.remove();
}

function upsertLink(rel: string, href: string) {
  let tag = document.head.querySelector<HTMLLinkElement>(`link[rel="${rel}"]`);
  if (!tag) {
    tag = document.createElement("link");
    tag.setAttribute("rel", rel);
    document.head.appendChild(tag);
  }
  tag.setAttribute("href", href);
}

function removeLink(rel: string) {
  document.head.querySelector(`link[rel="${rel}"]`)?.remove();
}

/**
 * Shortens text to at most `max` characters, cutting at a word boundary and ending in "..." when it
 * was cut.
 */
export function clipDescription(text: string, max: number = DESCRIPTION_MAX): string {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= max) {
    return flat;
  }
  const room = flat.slice(0, max - 3);
  const cut = room.lastIndexOf(" ");
  return `${(cut > 0 ? room.slice(0, cut) : room).replace(/[\s,;:.-]+$/, "")}...`;
}

/**
 * Returns a meta description for a dossier: the Wikipedia short description, else the lead's first
 * sentence, else a fixed line that names the pinned revision when there is one.
 */
export function dossierDescription(dossier: DossierView): string {
  const short = dossier.topic.description?.trim();
  if (short) {
    return clipDescription(short);
  }
  const lead = leadSentence(dossier);
  if (lead) {
    return clipDescription(lead);
  }
  const rev =
    dossier.citations.find((c) => c.role === "seed")?.pin.rev_id ??
    dossier.citations[0]?.pin.rev_id;
  return rev == null
    ? "A Wikipedia topic as a dossier: cited, pinned to one revision."
    : `Cited to Wikipedia revision ${rev}.`;
}

/**
 * Returns the robots directive of a dossier page. It is noindex only once the page has settled in
 * the error or unbuilt state, never while the dossier is still loading or building.
 */
export function dossierRobots(phase: BuildPhase): string {
  return phase === "error" || phase === "unbuilt" ? "noindex,follow" : "index,follow";
}

/** Returns whether the server wrote this page's head: its robots tag is in the HTML it sent. */
export function hasServerHead(): boolean {
  return document.head.querySelector('meta[name="robots"]') !== null;
}

/**
 * Sets the page's title, meta tags, canonical link and JSON-LD in effects, and removes the optional
 * ones when the page unmounts or stops setting them.
 */
export function useSeo({
  title,
  description = PITCH,
  path,
  suffix = true,
  robots = "index,follow",
  type = "website",
  modified,
  imageAlt = IMAGE_ALT,
  jsonLd,
  hold = false,
}: SeoInput) {
  useEffect(() => {
    if (hold) {
      return undefined;
    }

    const fullTitle = suffix ? `${title} - ${SITE_NAME}` : title;
    const url = `${SITE_URL}${path}`;
    const indexable = !robots.includes("noindex");

    document.title = fullTitle;
    upsertMeta("name", "description", description);
    upsertMeta("name", "robots", robots);
    upsertMeta("property", "og:type", type);
    upsertMeta("property", "og:site_name", SITE_NAME);
    upsertMeta("property", "og:locale", "en_US");

    upsertMeta("property", "og:title", fullTitle);
    upsertMeta("property", "og:description", description);
    upsertMeta("property", "og:image", OG_IMAGE);
    upsertMeta("property", "og:image:width", "1200");
    upsertMeta("property", "og:image:height", "630");
    upsertMeta("property", "og:image:alt", imageAlt);

    upsertMeta("name", "twitter:card", "summary_large_image");
    upsertMeta("name", "twitter:title", fullTitle);
    upsertMeta("name", "twitter:description", description);
    upsertMeta("name", "twitter:image", OG_IMAGE);
    upsertMeta("name", "twitter:image:alt", imageAlt);

    if (indexable) {
      upsertMeta("property", "og:url", url);
      upsertLink("canonical", url);
    } else {
      removeMeta("property", "og:url");
      removeLink("canonical");
    }

    if (type === "article" && modified) {
      upsertMeta("property", "article:modified_time", modified);
    } else {
      removeMeta("property", "article:modified_time");
    }

    return () => {
      removeMeta("property", "og:url");
      removeMeta("property", "article:modified_time");
      removeLink("canonical");
    };
  }, [title, description, path, suffix, robots, type, modified, imageAlt, hold]);

  const ld = jsonLd === undefined ? null : JSON.stringify(jsonLd);
  useEffect(() => {
    if (hold) {
      return undefined;
    }

    if (ld === null) {
      document.head.querySelector(`script#${LD_PAGE_ID}`)?.remove();
      return undefined;
    }

    // The server may have written this script already; reuse it, so the page has one.
    const script =
      document.head.querySelector<HTMLScriptElement>(`script#${LD_PAGE_ID}`) ??
      document.createElement("script");
    script.type = "application/ld+json";
    script.id = LD_PAGE_ID;
    script.textContent = ld;
    document.head.appendChild(script);

    return () => script.remove();
  }, [ld, hold]);
}

/** The about page's description, kept here so the head and the tests share it. */
export const ABOUT_DESCRIPTION =
  "Who built WKE: a 2025 university project by four people, rewritten in 2026 by Piotr Krzysztof Lis. Licences and credits.";

/** The author's Person node, written out in full wherever the site names its author. */
const AUTHOR_NODE = {
  "@type": "Person",
  "@id": AUTHOR.id,
  name: AUTHOR.name,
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

function contributorNode(person: Person): object {
  const hrefs = person.links.map((link) => link.href);
  return {
    "@type": "Person",
    ...(person.id ? { "@id": person.id } : {}),
    name: person.name,
    url: hrefs[0],
    sameAs: hrefs,
  };
}

/** Builds the home page's JSON-LD: a WebPage that belongs to the site-wide WebSite node. */
export function homeJsonLd(): object {
  return {
    "@context": "https://schema.org",
    "@type": "WebPage",
    "@id": `${SITE_URL}/#webpage`,
    url: `${SITE_URL}/`,
    isPartOf: { "@id": WEBSITE_ID },
  };
}

/** Builds the about page's JSON-LD: an AboutPage of the site by its author, mentioning the 2025 contributors. */
export function aboutJsonLd(): object {
  return {
    "@context": "https://schema.org",
    "@type": "AboutPage",
    "@id": `${SITE_URL}/about#webpage`,
    url: `${SITE_URL}/about`,
    name: "About",
    description: ABOUT_DESCRIPTION,
    isPartOf: { "@id": WEBSITE_ID },
    author: { "@id": AUTHOR.id },
    mentions: CONTRIBUTORS_2025.map(contributorNode),
  };
}

/**
 * Builds a dossier's JSON-LD: an Article based on the pinned revision, plus a breadcrumb of Home,
 * Dossiers and the title.
 */
export function dossierJsonLd(
  dossier: DossierView,
  path: string,
  headline: string,
  description: string,
): object {
  const url = `${SITE_URL}${path}`;
  const pin = dossier.citations.find((c) => c.role === "seed")?.pin ?? dossier.citations[0]?.pin;
  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Article",
        "@id": `${url}#article`,
        headline,
        description,
        url,
        mainEntityOfPage: url,
        inLanguage: "en",
        image: OG_IMAGE,
        ...(pin
          ? {
              datePublished: pin.rev_timestamp,
              dateModified: pin.rev_timestamp,
              isBasedOn: pin.permalink,
            }
          : {}),
        license: "https://creativecommons.org/licenses/by-sa/4.0/",
        isAccessibleForFree: true,
        publisher: { "@type": "Organization", name: SITE_NAME, url: `${SITE_URL}/` },
        author: { "@type": "Organization", name: "Wikipedia contributors" },
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          { "@type": "ListItem", position: 1, name: "Home", item: `${SITE_URL}/` },
          { "@type": "ListItem", position: 2, name: "Dossiers", item: `${SITE_URL}/t/` },
          { "@type": "ListItem", position: 3, name: headline, item: url },
        ],
      },
    ],
  };
}

/** JSON-LD WebSite object with the search action, injected once by the root layout. */
export const WEBSITE_JSON_LD = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  "@id": WEBSITE_ID,
  name: SITE_NAME,
  alternateName: "Wikipedia Knowledge Explorer",
  description: PITCH,
  url: `${SITE_URL}/`,
  author: AUTHOR_NODE,
  publisher: AUTHOR_NODE,
  potentialAction: {
    "@type": "SearchAction",
    target: { "@type": "EntryPoint", urlTemplate: `${SITE_URL}/?q={search_term_string}` },
    "query-input": "required name=search_term_string",
  },
};
