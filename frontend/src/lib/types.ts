/** API types mirroring the backend Pydantic schemas. */

export type Difficulty = "beginner" | "intermediate" | "advanced";
export type ArrangementType = "chords" | "chords_lyrics" | "tab" | "fingerstyle" | "bass";
export type Spelling = "auto" | "sharp" | "flat";
export type Naming = "standard" | "latin" | "german";
export type EventSource = "manual" | "analysis_baseline" | "analysis_model" | "corrected";

export interface User {
  id: number;
  username: string;
  email: string;
  role: "user" | "moderator";
  display_name: string | null;
  bio: string | null;
  created_at: string;
}

export interface PublicUser {
  id: number;
  username: string;
  display_name: string | null;
  bio: string | null;
  created_at: string;
}

export interface Contributor {
  id: number;
  username: string;
  display_name: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface Media {
  id: number;
  provider: "youtube";
  external_id: string;
  title: string | null;
  channel: string | null;
  added_by_id: number | null;
  created_at: string;
}

export interface SongSummary {
  id: number;
  title: string;
  artist: string;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  arrangement_count: number;
  keys: string[];
  difficulties: Difficulty[];
  arrangement_types: ArrangementType[];
  total_views: number;
  has_video: boolean;
}

export interface SongDetail extends SongSummary {
  created_by_id: number | null;
  media: Media[];
}

export interface ArrangementSummary {
  id: number;
  song_id: number;
  song_title: string;
  song_artist: string;
  title: string;
  arrangement_type: ArrangementType;
  original_key: string | null;
  capo_fret: number;
  tuning: string;
  difficulty: Difficulty;
  status: "draft" | "published";
  validation_status: "unreviewed" | "community_verified" | "disputed";
  source_type: "user" | "analysis_baseline" | "analysis_model";
  contributor: Contributor;
  version: number;
  view_count: number;
  rating_average: number | null;
  rating_count: number;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface Segment {
  text: string;
  chord: boolean;
  /** Transposed chord in standard naming (for diagram lookups). */
  value: string | null;
}

export interface SheetLine {
  kind: "section" | "chord" | "tab" | "inline" | "text" | "blank";
  text: string;
  segments: Segment[];
  section: string | null;
  /** Playback position of the line in seconds, from its time tag. */
  time?: number | null;
}

export interface SheetSection {
  title: string;
  start_line: number;
  line_count: number;
}

export interface SheetView {
  semitones: number;
  key: string | null;
  lines: SheetLine[];
  sections: SheetSection[];
  chords: string[];
  chords_display: string[];
  unsupported_chords: string[];
}

export interface ChordEvent {
  id: number;
  chord_name: string;
  start_time_seconds: number | null;
  duration_seconds: number | null;
  event_order: number;
  confidence_score: number | null;
  source_type: EventSource;
  section_title: string | null;
}

export interface ArrangementDetail extends ArrangementSummary {
  tempo_bpm: number | null;
  tablature_content: string;
  lyrics_rights_confirmed: boolean;
  analysis_method: string | null;
  analysis_version: string | null;
  sections: { id: number; title: string; section_order: number; start_line: number; line_count: number }[];
  chord_events: ChordEvent[];
  pending_proposals: number;
  pending_corrections: number;
  my_rating: number | null;
  view: SheetView;
  /** Transposed timeline labels in the selected naming system. */
  event_display: string[];
  /** Transposed timeline labels in standard naming. */
  event_chords: string[];
}

export interface ChordEventInput {
  chord_name: string;
  start_time_seconds?: number | null;
  duration_seconds?: number | null;
  section_title?: string | null;
}

export interface ArrangementContent {
  title: string;
  arrangement_type: ArrangementType;
  original_key: string | null;
  tempo_bpm: number | null;
  tuning: string;
  capo_fret: number;
  difficulty: Difficulty;
  tablature_content: string;
  chord_events: ChordEventInput[];
}

export interface Revision {
  id: number;
  revision_number: number;
  change_summary: string;
  user: PublicUser | null;
  created_at: string;
  snapshot: ArrangementContent & { chord_events: (ChordEventInput & { source_type: EventSource })[] };
}

export interface Proposal {
  id: number;
  arrangement_id: number;
  base_version: number;
  change_summary: string;
  status: "pending" | "accepted" | "rejected";
  user: Contributor;
  created_at: string;
  reviewed_at: string | null;
  snapshot: ArrangementContent;
}

export interface Correction {
  id: number;
  chord_event_id: number;
  arrangement_id: number;
  original_chord: string;
  proposed_chord: string;
  comment: string | null;
  review_status: "pending" | "accepted" | "rejected";
  user: Contributor;
  created_at: string;
}

export interface Voicing {
  frets: number[];
  fingers: number[] | null;
  base_fret: number;
  barre_fret: number | null;
  source: "curated" | "movable";
  shape: string;
}

export interface ChordInfo {
  name: string;
  display: string;
  root: string;
  quality: string;
  quality_label: string;
  notes: string[];
  intervals: number[];
  bass: string | null;
  voicings: Voicing[];
}

export interface DictionaryEntry {
  name: string;
  quality: string;
  quality_label: string;
  voicing_count: number;
}

export interface DictionaryResponse {
  roots: string[];
  qualities: DictionaryEntry[];
  entries: DictionaryEntry[];
}

export interface TransposeResponse {
  results: { original: string; result: string; display: string; supported: boolean; error: string | null }[];
  key: string | null;
}

export interface HomeFeed {
  popular: SongSummary[];
  recent_songs: SongSummary[];
  recent_arrangements: ArrangementSummary[];
  beginner_friendly: SongSummary[];
  total_published: number;
}

export interface Favorite {
  id: number;
  created_at: string;
  song: SongSummary | null;
  arrangement: ArrangementSummary | null;
}

export interface ActivityItem {
  kind: "revision" | "proposal" | "correction";
  arrangement_id: number;
  song_id: number;
  arrangement_title: string;
  song_title: string;
  summary: string;
  status: string | null;
  created_at: string;
}

export interface ProfileResponse {
  user: PublicUser;
  arrangements: ArrangementSummary[];
  stats: Record<string, number>;
}

export interface AnalysisMethodInfo {
  name: string;
  version: string;
  kind: "model" | "baseline";
  description: string;
  confidence_meaning: string | null;
  available: boolean;
  unavailable_reason: string | null;
  default: boolean;
  /** Supports separation, lyrics and the other pipeline options. */
  pipeline: boolean;
}

export interface AnalysisCapabilities {
  separation: { available: boolean; reason: string | null };
  lyrics: { available: boolean; reason: string | null };
  lyrics_models: string[];
  languages: string[];
  extensions: string[];
  /** A worker has reported at least once (analysis is configured). */
  worker_known: boolean;
  /** A worker is connected now; otherwise new analyses wait in the queue. */
  worker_online: boolean;
}

export type ChordSource = "mix" | "instrumental";

export interface EstimatedChord {
  chord: string;
  start: number;
  end: number;
  confidence: number | null;
  uncertain?: boolean;
  /** Likeliest chord of an uncertain segment, offered for review only. */
  guess?: string | null;
  bar?: number | null;
  beat?: number | null;
}

export interface LyricLine {
  text: string;
  start: number;
  end: number;
  words: { text: string; start: number; end: number; probability?: number | null }[];
}

export interface AnalysisResult {
  method: { name: string; version: string; kind: "model" | "baseline"; description: string; confidence_meaning: string | null };
  duration_seconds: number;
  events: EstimatedChord[];
  key: string | null;
  key_confidence: number | null;
  tempo_bpm: number | null;
  warnings: string[];
  metadata: Record<string, unknown>;
  // Absent in results saved before the full pipeline existed.
  rhythm?: {
    tempo_bpm: number | null;
    beats_per_bar: number | null;
    beats: { time: number; bar: number | null; position: number | null }[];
    tempo_changes: { start: number; bpm: number }[];
    tracker: string;
  } | null;
  lyrics?: { language: string | null; language_probability: number | null; lines: LyricLine[]; transcriber: string } | null;
  chord_source?: ChordSource;
  comparison?: { source: ChordSource; events: EstimatedChord[]; agreement: number } | null;
}

export interface AnalysisJob {
  id: string;
  status: "queued" | "processing" | "done" | "failed";
  stage: string;
  progress: number;
  display_filename: string;
  method: string | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  result: AnalysisResult | null;
  /** True when an earlier identical analysis was returned instead of starting a new one. */
  reused?: boolean;
  /** 1 = next to be analysed; only while queued. */
  queue_position?: number | null;
  worker_online?: boolean;
}

export type AnalysisJobSummary = Pick<AnalysisJob, "id" | "status" | "stage" | "display_filename" | "created_at">;

export interface VideoInfo {
  video_id: string;
  title: string | null;
  channel: string | null;
  thumbnail_url: string | null;
  metadata_available: boolean;
}

export interface SystemInfo {
  app: { name: string; tagline: string };
  version: string;
  environment: string;
  youtube_metadata_configured: boolean;
  analyzers: { name: string; kind: string; available: boolean; reason: string | null }[];
  analysis_worker_online?: boolean;
  max_upload_mb: number;
  max_analysis_seconds: number;
  storage?: {
    data_dir: string;
    database: string;
    database_bytes: number | null;
    temp_dir: string;
    temp_bytes: number;
    backup_dir: string;
  };
}
