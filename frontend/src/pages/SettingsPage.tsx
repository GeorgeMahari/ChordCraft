import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { api } from "../lib/api";
import type { AnalysisMethodInfo, Naming, Spelling, SystemInfo } from "../lib/types";
import { useT, availableLocales } from "../i18n";
import { useSettings } from "../stores/settings";
import { formatBytes } from "../lib/format";
import { Card, SectionHeader } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { Input, Select } from "../components/ui/Field";
import { toast } from "../components/ui/Toast";

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 border-t border-border py-2 first:border-t-0 sm:flex-row sm:justify-between">
      <span className="text-sm text-muted">{label}</span>
      <span className="break-all font-mono text-xs sm:text-right">{value}</span>
    </div>
  );
}

export default function SettingsPage() {
  const t = useT();
  const settings = useSettings();
  const system = useQuery({ queryKey: ["system"], queryFn: () => api<SystemInfo>("/api/system/info") });
  const methods = useQuery({ queryKey: ["audio-methods"], queryFn: () => api<AnalysisMethodInfo[]>("/api/audio/methods") });

  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <SectionHeader as="h1" title={t.settings.title} />
      <Card className="grid gap-4 p-5 sm:grid-cols-2">
        <h2 className="text-sm font-semibold sm:col-span-2">{t.settings.appearance}</h2>
        <Select label={t.settings.theme} value={settings.theme} onChange={(e) => settings.set({ theme: e.target.value as "dark" | "light" })}>
          <option value="dark">{t.settings.dark}</option>
          <option value="light">{t.settings.light}</option>
        </Select>
        <Select label={t.settings.language} hint={t.settings.languageNote} value={settings.locale} onChange={(e) => settings.set({ locale: e.target.value })}>
          {availableLocales.map((l) => (
            <option key={l} value={l}>{l === "ro" ? "Română" : l}</option>
          ))}
        </Select>
        <Select label={t.settings.notation} value={settings.naming} onChange={(e) => settings.set({ naming: e.target.value as Naming })}>
          <option value="standard">{t.transpose.namingStandard}</option>
          <option value="latin">{t.transpose.namingLatin}</option>
          <option value="german">{t.transpose.namingGerman}</option>
        </Select>
        <Select label={t.transpose.spelling} value={settings.spelling} onChange={(e) => settings.set({ spelling: e.target.value as Spelling })}>
          <option value="auto">{t.transpose.spellingAuto}</option>
          <option value="sharp">{t.transpose.spellingSharp}</option>
          <option value="flat">{t.transpose.spellingFlat}</option>
        </Select>
      </Card>

      <Card className="grid gap-4 p-5 sm:grid-cols-2">
        <h2 className="text-sm font-semibold sm:col-span-2">{t.settings.defaults}</h2>
        <Input label={t.settings.tuning} className="font-mono" value={settings.defaultTuning} onChange={(e) => settings.set({ defaultTuning: e.target.value })} />
        <Select label={t.settings.capo} value={settings.defaultCapo} onChange={(e) => settings.set({ defaultCapo: Number(e.target.value) })}>
          {Array.from({ length: 13 }, (_, n) => (
            <option key={n} value={n}>{n === 0 ? t.song.noCapo : t.song.capoFret(n)}</option>
          ))}
        </Select>
      </Card>

      <Card className="flex flex-col gap-4 p-5">
        <h2 className="text-sm font-semibold">{t.settings.analysis}</h2>
        {methods.data && (
          <Select label={t.settings.analysisMethod} value={settings.analysisMethod ?? methods.data.find((m) => m.default)?.name ?? ""} onChange={(e) => settings.set({ analysisMethod: e.target.value })}>
            {methods.data.map((m) => (
              <option key={m.name} value={m.name}>{m.name} ({m.kind}) — {m.available ? t.settings.analyzerOn : t.settings.analyzerOff}</option>
            ))}
          </Select>
        )}
      </Card>

      <Card className="flex flex-col gap-3 p-5">
        <h2 className="text-sm font-semibold">{t.settings.integrations}</h2>
        {system.data && (
          <p className="flex items-start gap-2 text-sm">
            {system.data.youtube_metadata_configured ? <CheckCircle2 size={16} className="mt-0.5 text-success" /> : <XCircle size={16} className="mt-0.5 text-warning" />}
            {system.data.youtube_metadata_configured ? t.settings.youtubeOn : t.settings.youtubeOff}
          </p>
        )}
        {system.data?.analyzers.map((a) => (
          <p key={a.name} className="flex items-start gap-2 text-sm">
            {a.available ? <CheckCircle2 size={16} className="mt-0.5 text-success" /> : <XCircle size={16} className="mt-0.5 text-warning" />}
            {a.name} ({a.kind}): {a.available ? t.settings.analyzerOn : a.reason}
          </p>
        ))}
      </Card>

      <Card className="flex flex-col gap-3 p-5">
        <h2 className="text-sm font-semibold">{t.settings.storage}</h2>
        <p className="text-sm text-muted">{t.settings.storageNote}</p>
        {system.data?.storage ? (
          <div>
            <Row label={t.settings.dataDir} value={system.data.storage.data_dir} />
            <Row label={t.settings.database} value={`${system.data.storage.database} (${formatBytes(system.data.storage.database_bytes)})`} />
            <Row label={t.settings.tempDir} value={`${system.data.storage.temp_dir} (${formatBytes(system.data.storage.temp_bytes)})`} />
            <Row label={t.settings.backups} value={system.data.storage.backup_dir} />
          </div>
        ) : (
          <p className="text-xs text-subtle">{t.settings.storageHidden}</p>
        )}
        <p className="text-xs text-subtle">{t.settings.backupHint}</p>
        <Button
          variant="secondary"
          className="self-start"
          onClick={() => {
            settings.reset();
            toast.info(t.settings.resetDone);
          }}
        >
          {t.settings.resetLocal}
        </Button>
      </Card>
    </div>
  );
}
