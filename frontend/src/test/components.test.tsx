import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { App } from "../App";
import { CatalogPage } from "../pages/CatalogPage";
import { HomePage } from "../pages/HomePage";
import { TransposeControl } from "../components/music/TransposeControl";
import { ArrangementView } from "../components/arrangement/ArrangementView";
import EditorPage from "../pages/EditorPage";
import { useSettings } from "../stores/settings";
import type { ArrangementDetail, HomeFeed, Page, SongSummary } from "../lib/types";
import { mockFetch, renderWithProviders, setAuth, testUser } from "./utils";

const song: SongSummary = {
  id: 7,
  title: "Amazing Grace",
  artist: "John Newton",
  is_demo: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  arrangement_count: 2,
  keys: ["G"],
  difficulties: ["beginner"],
  arrangement_types: ["chords_lyrics"],
  total_views: 0,
  has_video: false,
};
const page = (items: SongSummary[]): Page<SongSummary> => ({ items, total: items.length, page: 1, page_size: 20, pages: 1 });

function arrangement(overrides: Partial<ArrangementDetail> = {}): ArrangementDetail {
  return {
    id: 3,
    song_id: 7,
    song_title: "Amazing Grace",
    song_artist: "John Newton",
    title: "Acorduri în G",
    arrangement_type: "chords",
    original_key: "G",
    capo_fret: 0,
    tuning: "E A D G B E",
    difficulty: "beginner",
    status: "published",
    validation_status: "unreviewed",
    source_type: "user",
    contributor: { id: 99, username: "demo", display_name: "Date demonstrative" },
    version: 1,
    view_count: 0,
    rating_average: null,
    rating_count: 0,
    is_demo: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    tempo_bpm: 72,
    tablature_content: "[Strofa]\nG  C  G\n",
    lyrics_rights_confirmed: true,
    analysis_method: null,
    analysis_version: null,
    sections: [],
    chord_events: [],
    pending_proposals: 0,
    pending_corrections: 0,
    my_rating: null,
    view: {
      semitones: 0,
      key: "G",
      lines: [
        { kind: "section", text: "[Strofa]", segments: [{ text: "[Strofa]", chord: false, value: null }], section: "Strofa" },
        {
          kind: "chord",
          text: "G  C  G",
          segments: [
            { text: "G", chord: true, value: "G" },
            { text: "  ", chord: false, value: null },
            { text: "C", chord: true, value: "C" },
          ],
          section: "Strofa",
        },
      ],
      sections: [{ title: "Strofa", start_line: 0, line_count: 2 }],
      chords: ["G", "C"],
      chords_display: ["G", "C"],
      unsupported_chords: [],
    },
    event_display: [],
    event_chords: [],
    ...overrides,
  };
}

const chordInfo = { name: "G", display: "G", root: "G", quality: "", quality_label: "Major", notes: ["G", "B", "D"], intervals: [0, 4, 7], bass: null, voicings: [] };

beforeEach(() => {
  setAuth(null);
  useSettings.getState().reset();
});
afterEach(() => vi.unstubAllGlobals());

describe("navigation", () => {
  it("renders the shell and navigates to the catalog", async () => {
    mockFetch([
      { path: "/api/auth/me", body: null },
      { path: "/api/home", body: { popular: [], recent_songs: [song], recent_arrangements: [], beginner_friendly: [], total_published: 2 } satisfies HomeFeed },
      { path: "/api/songs", body: page([song]) },
    ]);
    renderWithProviders(<App />);
    expect(await screen.findByText("Adăugate recent")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Navigare principală" });
    await userEvent.click(within(nav).getByRole("link", { name: /Catalog/ }));
    expect(await screen.findByRole("heading", { name: "Catalog de melodii" })).toBeInTheDocument();
    expect(await screen.findByText("Amazing Grace")).toBeInTheDocument();
  });

  it("redirects protected pages to login for anonymous visitors", async () => {
    mockFetch([{ path: "/api/auth/me", body: null }]);
    renderWithProviders(<App />, { route: "/editor/new" });
    expect(await screen.findByRole("heading", { name: "Autentificare" })).toBeInTheDocument();
  });
});

describe("home", () => {
  it("shows an honest empty state when the catalog is empty", async () => {
    mockFetch([{ path: "/api/home", body: { popular: [], recent_songs: [], recent_arrangements: [], beginner_friendly: [], total_published: 0 } }]);
    renderWithProviders(<HomePage />);
    expect(await screen.findByText("Catalogul este gol")).toBeInTheDocument();
  });

  it("shows API errors with a retry button", async () => {
    mockFetch([{ path: "/api/home", status: 500, body: { error: { code: "internal_error", message: "A apărut o eroare internă.", details: null } } }]);
    renderWithProviders(<HomePage />);
    expect(await screen.findByText("A apărut o eroare internă.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Încearcă din nou" })).toBeInTheDocument();
  });
});

describe("catalog search", () => {
  it("sends search filters to the API and shows results", async () => {
    const { calls } = mockFetch([
      { path: "/api/songs", handler: (url) => (url.searchParams.get("chord") === "Am" ? page([]) : page([song])) },
    ]);
    renderWithProviders(
      <Routes>
        <Route path="/catalog" element={<CatalogPage />} />
      </Routes>,
      { route: "/catalog" },
    );
    expect(await screen.findByText("Amazing Grace")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Conține acordul"), "Am");
    await userEvent.click(screen.getByRole("button", { name: "Caută" }));
    expect(await screen.findByText("Nicio melodie nu corespunde filtrelor.")).toBeInTheDocument();
    expect(calls.at(-1)!.url.searchParams.get("chord")).toBe("Am");
  });
});

describe("transpose control", () => {
  it("steps semitones and resets to the original key", async () => {
    const onChange = vi.fn();
    const { rerender } = renderWithProviders(<TransposeControl semitones={0} onChange={onChange} originalKey="Am" currentKey="Am" />);
    await userEvent.click(screen.getByRole("button", { name: "Un semiton mai sus" }));
    expect(onChange).toHaveBeenLastCalledWith(1);
    await userEvent.click(screen.getByRole("button", { name: "Un semiton mai jos" }));
    expect(onChange).toHaveBeenLastCalledWith(-1);
    expect(screen.getByRole("button", { name: "Tonalitatea originală" })).toBeDisabled();
    rerender(<TransposeControl semitones={-2} onChange={onChange} originalKey="Am" currentKey="Gm" />);
    expect(screen.getByText("-2")).toBeInTheDocument();
  });

  it("changes the notation preference", async () => {
    renderWithProviders(<TransposeControl semitones={0} onChange={() => {}} />);
    await userEvent.selectOptions(screen.getByLabelText("Notație"), "latin");
    expect(useSettings.getState().naming).toBe("latin");
  });
});

describe("auth-dependent arrangement actions", () => {
  const routes = [
    { path: /^\/api\/chords\//, body: chordInfo },
    { path: "/api/favorites", body: [] },
  ];

  it("anonymous visitors see no edit button and are prompted to log in to propose", async () => {
    mockFetch(routes);
    renderWithProviders(<ArrangementView arrangement={arrangement()} semitones={0} onSemitones={() => {}} />);
    expect(screen.queryByRole("link", { name: /Editează/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Propune o îmbunătățire/ })).toHaveAttribute("href", "/login");
  });

  it("owners get the edit action", async () => {
    setAuth({ ...testUser, id: 99 });
    mockFetch(routes);
    renderWithProviders(<ArrangementView arrangement={arrangement()} semitones={0} onSemitones={() => {}} />);
    expect(screen.getByRole("link", { name: /Editează/ })).toHaveAttribute("href", "/editor/3");
    expect(screen.queryByRole("button", { name: /Raportează/ })).not.toBeInTheDocument();
  });

  it("other users can propose improvements and report", async () => {
    setAuth(testUser);
    mockFetch(routes);
    renderWithProviders(<ArrangementView arrangement={arrangement()} semitones={0} onSemitones={() => {}} />);
    expect(screen.getByRole("link", { name: /Propune o îmbunătățire/ })).toHaveAttribute("href", "/editor/3/propose");
    expect(screen.getByRole("button", { name: /Raportează/ })).toBeInTheDocument();
  });

  it("renders the sheet and the 'not synchronized' state is explicit in the timeline text", async () => {
    mockFetch(routes);
    renderWithProviders(<ArrangementView arrangement={arrangement()} semitones={0} onSemitones={() => {}} />);
    expect(screen.getByTestId("sheet").textContent).toContain("G  C");
    expect(screen.getByText("Nicio cronologie de acorduri definită.")).toBeInTheDocument();
  });
});

describe("tablature editor", () => {
  const editorRoutes = [
    { method: "POST", path: "/api/chords/render-sheet", body: arrangement().view },
    { path: "/api/songs/check", body: null },
  ];

  it("validates required fields before saving", async () => {
    setAuth(testUser);
    const { calls } = mockFetch(editorRoutes);
    renderWithProviders(<EditorPage mode="create" />, { route: "/editor/new" });
    await userEvent.click(await screen.findByRole("button", { name: "Publică" }));
    expect(await screen.findByText("Titlul este obligatoriu.")).toBeInTheDocument();
    expect(screen.getByText("Titlul melodiei și artistul sunt obligatorii.")).toBeInTheDocument();
    expect(screen.getByText("Confirmarea drepturilor este necesară pentru publicare.")).toBeInTheDocument();
    expect(calls.some((c) => c.url.pathname === "/api/arrangements")).toBe(false);
  });

  it("preserves whitespace and shows server errors", async () => {
    setAuth(testUser);
    let sent: Record<string, unknown> | null = null;
    mockFetch([
      ...editorRoutes,
      {
        method: "POST",
        path: "/api/arrangements",
        status: 409,
        handler: (_url, init) => {
          sent = JSON.parse(String(init.body));
          return { error: { code: "duplicate_arrangement", message: "Ai publicat deja un aranjament identic pentru această melodie.", details: null } };
        },
      },
    ]);
    renderWithProviders(<EditorPage mode="create" />, { route: "/editor/new" });
    await userEvent.type(await screen.findByLabelText("Titlul melodiei"), "Test");
    await userEvent.type(screen.getByLabelText("Artist"), "Eu");
    await userEvent.type(screen.getByLabelText("Titlul aranjamentului"), "Varianta 1");
    const content = screen.getByLabelText("Conținut");
    await userEvent.type(content, "  Am   F{enter}{enter}e|--0--|");
    await userEvent.click(screen.getByRole("button", { name: "Salvează ciornă" }));
    expect(await screen.findByText("Ai publicat deja un aranjament identic pentru această melodie.")).toBeInTheDocument();
    await waitFor(() => expect(sent).not.toBeNull());
    expect(sent!.tablature_content).toBe("  Am   F\n\ne|--0--|");
    expect(sent!.status).toBe("draft");
    expect(sent!.new_song).toEqual({ title: "Test", artist: "Eu" });
  });
});
