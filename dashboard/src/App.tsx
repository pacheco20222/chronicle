import { useEffect, useMemo, useState, type ReactNode } from "react";

import { callTool } from "./api/rpc";
import { VaultControls, VaultProjectToggle } from "./components/VaultControls";
import { GraphScene } from "./components/GraphScene";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Card, CardContent, CardHeader } from "./components/ui/card";
import { Checkbox } from "./components/ui/checkbox";
import { Input } from "./components/ui/input";
import { ScrollArea } from "./components/ui/scroll-area";
import { colorForType, TYPE_COLORS, type DashboardSnapshot, type JobStatus, type VaultStatus, type GraphEdge, type GraphNode, type ProjectCard, type ScopeNode } from "./types";

type Tab = "graph" | "projects" | "control";
const STATUS_COLORS = { active: "#f2d68f", resolved: "#9ba8bd", superseded: "#667187", wrong: "#667187" };

function readRoute(): { tab: Tab; project: string | null } {
  const params = new URLSearchParams(window.location.search);
  const rawTab = params.get("tab");
  return { tab: rawTab === "projects" || rawTab === "control" ? rawTab : "graph", project: params.get("project") };
}

function navigate(tab: Tab, project: string | null = null) {
  const params = new URLSearchParams({ tab });
  if (project) params.set("project", project);
  window.history.pushState({}, "", `${window.location.pathname}?${params}`);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function truncate(value: string, length = 150) {
  return value.length > length ? `${value.slice(0, length - 1)}…` : value;
}

function GraphLegend({ query, onQueryChange, onSearch, searching, results, showSemanticEdges, onSemanticToggle }: { query: string; onQueryChange: (value: string) => void; onSearch: () => void; searching: boolean; results: GraphNode[]; showSemanticEdges: boolean; onSemanticToggle: (checked: boolean) => void }) {
  return <div className="chart-plate graph-legend" aria-label="Graph legend">
    <div className="plate-label">chart key</div>
    <div className="legend-section"><span className="legend-heading">status</span>{Object.entries(STATUS_COLORS).map(([status, color]) => <span className="legend-item" key={status}><i className="legend-star" style={{ backgroundColor: color, boxShadow: `0 0 10px ${color}` }} />{status}</span>)}</div>
    <div className="legend-section"><span className="legend-heading">links</span><span className="legend-item"><Checkbox checked={showSemanticEdges} onCheckedChange={(checked) => onSemanticToggle(checked === true)} aria-label="Show semantic similarity edges" /><i className="legend-line semantic-line" />semantic similarity</span><span className="legend-item"><i className="legend-line explicit-line" />typed relation / direction</span></div>
    <div className="legend-section"><span className="legend-heading">memory taxonomy</span><TypeStrip /></div>
    <div className="graph-search"><Input value={query} onChange={(event) => onQueryChange(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") onSearch(); }} placeholder="search memories" aria-label="Search memories" /><Button onClick={onSearch} disabled={searching}>{searching ? "..." : "Find"}</Button></div>
    {results.length > 0 && <div className="search-results">{results.map((result) => <div key={result.id} className="search-result"><span>{result.project}</span>{truncate(result.content, 100)}</div>)}</div>}
  </div>;
}

function TypeStrip() {
  return <div className="type-strip" aria-label="Memory types">{Object.entries(TYPE_COLORS).map(([type, color]) => <span key={type} className="type-mark" style={{ color }}><i style={{ backgroundColor: color }} />{type}</span>)}</div>;
}

function GraphTab({ snapshot, project, selectedId, onSelect, onSelectScope }: { snapshot: DashboardSnapshot; project: string | null; selectedId: string | null; onSelect: (node: GraphNode) => void; onSelectScope: (scope: ScopeNode) => void }) {
  const nodes = useMemo(() => project ? snapshot.graph.nodes.filter((node) => node.project === project) : snapshot.graph.nodes, [project, snapshot.graph.nodes]);
  const ids = useMemo(() => new Set(nodes.map((node) => node.id)), [nodes]);
  const edges = useMemo(() => snapshot.graph.edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target)), [ids, snapshot.graph.edges]);
  const scopes = snapshot.graph.scopes;
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<GraphNode[]>([]);
  const [searching, setSearching] = useState(false);
  const [showSemanticEdges, setShowSemanticEdges] = useState(true);

  async function search() {
    if (!query.trim()) return;
    setSearching(true);
    try { setResults(await callTool<GraphNode[]>("memory_search_global", { query, k: 8 }) || []); } finally { setSearching(false); }
  }

  return <section className="graph-workspace" aria-label="Memory graph">
    {snapshot.semantic === false && <div className="semantic-note mono" role="note">Keyword search only: memories show without similarity links. Run <b>chronicle semantic enable</b> to add them.</div>}
    <div className="graph-canvas"><GraphScene nodes={nodes} edges={edges} scopes={scopes} selectedId={selectedId} onSelect={onSelect} onSelectScope={onSelectScope} showSemanticEdges={showSemanticEdges} /></div>
    <GraphLegend query={query} onQueryChange={setQuery} onSearch={() => void search()} searching={searching} results={results} showSemanticEdges={showSemanticEdges} onSemanticToggle={setShowSemanticEdges} /><div className="graph-hint mono">drag / scroll to orbit · click node or core to focus</div>
  </section>;
}

function ProjectCardView({ project, onView, vault, onRefresh, running }: { project: ProjectCard; onView: () => void; vault: VaultStatus; onRefresh: () => Promise<unknown>; running: boolean }) {
  return <Card className="project-plate"><CardHeader><div className="project-title-row"><h2>{project.name}</h2><Badge>{project.node_count} stars</Badge></div><p className="project-path mono" title={project.paths[0]}>{project.paths[0] || "unregistered path"}</p></CardHeader><CardContent className="project-card-content"><div className="project-stats"><div><strong>{project.node_count.toLocaleString()}</strong><span className="mono">stars</span></div><div><strong>{project.edge_count.toLocaleString()}</strong><span className="mono">edges</span></div></div><div className="type-chips">{Object.entries(project.type_counts).map(([type, count]) => <span key={type} className="type-chip" style={{ color: colorForType(type), borderColor: `${colorForType(type)}55` }}><i style={{ backgroundColor: colorForType(type) }} />{type} <b>{count}</b></span>)}</div><VaultProjectToggle project={project.name} vault={vault} onRefresh={onRefresh} running={running} /><Button className="view-graph-button" onClick={onView}>View graph <span aria-hidden="true">→</span></Button></CardContent></Card>;
}

type FolderListing = { path: string; parent: string | null; folders: string[] };

function baseName(path: string) {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? "";
}

function joinPath(folder: string, child: string) {
  const separator = folder.includes("\\") ? "\\" : "/";
  return `${folder.replace(/[\\/]$/, "")}${separator}${child}`;
}

function AddProjectDialog({ onClose, onStarted }: { onClose: () => void; onStarted: () => void }) {
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [pathInput, setPathInput] = useState("");
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [type, setType] = useState("note");
  const [message, setMessage] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  async function open(path?: string) {
    try {
      const next = await callTool<FolderListing>("memory_list_folders", path ? { path } : {});
      setListing(next);
      setPathInput(next.path);
      if (!nameTouched) setName(baseName(next.path));
      setMessage(null);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not open that folder");
    }
  }
  useEffect(() => { void open(); }, []);

  async function add() {
    if (!listing) return;
    setAdding(true);
    try {
      await callTool("memory_add_project", { folder: listing.path, name, type });
      onStarted();
      onClose();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not add the project");
      setAdding(false);
    }
  }

  return <div className="dialog-backdrop" onClick={onClose}><div className="dialog case-plate" role="dialog" aria-modal="true" aria-label="Add a project" onClick={(event) => event.stopPropagation()}>
    <div className="plate-label">add project index</div>
    <p className="dialog-help">Pick the project's folder. Its .md and .txt files are read into memory; add the same folder again later to pick up changes.</p>
    <form className="dialog-row" onSubmit={(event) => { event.preventDefault(); void open(pathInput); }}><Input value={pathInput} onChange={(event) => setPathInput(event.target.value)} aria-label="Folder path" className="mono" /><Button type="submit" variant="ghost">Go</Button></form>
    <ScrollArea className="folder-list"><ul>
      {listing?.parent && <li><button className="folder-row" onClick={() => void open(listing.parent!)}>.. (up)</button></li>}
      {listing?.folders.map((folder) => <li key={folder}><button className="folder-row" onClick={() => void open(joinPath(listing.path, folder))}>{folder}</button></li>)}
      {listing && listing.folders.length === 0 && <li className="control-note">No sub-folders here.</li>}
    </ul></ScrollArea>
    <div className="dialog-row"><label className="dialog-field">name<Input value={name} onChange={(event) => { setName(event.target.value); setNameTouched(true); }} /></label><label className="dialog-field">memory type<select className="search-input" value={type} onChange={(event) => setType(event.target.value)}>{Object.keys(TYPE_COLORS).map((option) => <option key={option} value={option}>{option}</option>)}</select></label></div>
    {message && <p className="control-note" role="alert">{message}</p>}
    <div className="dialog-row dialog-actions"><Button variant="ghost" onClick={onClose}>Cancel</Button><Button onClick={() => void add()} disabled={!listing || !name.trim() || adding}>{adding ? "Adding ..." : "Add this folder"}</Button></div>
  </div></div>;
}

// Top-right buttons plus the progress strip under the top bar. One shared job on the server.
function ProjectActions({ onFinished, job, onJobChange, pollKey, onStarted }: { onFinished: () => void; job: JobStatus | null; onJobChange: (job: JobStatus) => void; pollKey: number; onStarted: (job: JobStatus) => void }) {
  const [failure, setFailure] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [adding, setAdding] = useState(false);
  const running = job?.status === "running";

  // Poll while a job runs; also picks up the refresh that started with the dashboard.
  useEffect(() => {
    setFailure(null);
    let alive = true;
    let wasRunning = job?.status === "running";
    let timer: number | undefined;
    async function poll() {
      try {
        const next = await callTool<JobStatus>("memory_refresh_status");
        if (!alive) return;
        onJobChange(next);
        if (wasRunning && next.status !== "running") onFinished();
        wasRunning = next.status === "running";
        if (next.status === "running") timer = window.setTimeout(poll, 1000);
      } catch (reason) {
        if (alive) setFailure(reason instanceof Error ? reason.message : "Could not read progress");
      }
    }
    void poll();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [pollKey]);

  useEffect(() => {
    if (!running) return;
    const startedAt = Date.now();
    setElapsed(0);
    const tick = window.setInterval(() => setElapsed(Math.round((Date.now() - startedAt) / 1000)), 1000);
    return () => window.clearInterval(tick);
  }, [running]);

  async function updateAll() {
    setFailure(null);
    try {
      onStarted(await callTool<JobStatus>("memory_refresh_all"));
    } catch (reason) {
      setFailure(reason instanceof Error ? reason.message : "Could not start the update");
    }
  }

  const percent = job && job.total > 0 ? Math.round((job.done / job.total) * 100) : 0;
  const detail = !job ? "" : running
    ? job.total === 0 ? `${job.label} ...` : `${job.label}: ${job.done.toLocaleString()} / ${job.total.toLocaleString()} · ${percent}% · ${elapsed}s`
    : job.status === "done" ? `${job.label}: done (${job.total.toLocaleString()})` : "";
  const message = failure || (job?.status === "error" ? job.error : null);
  return <>
    <div className="project-actions"><Button variant="soft" onClick={() => setAdding(true)} disabled={running}>Add project</Button><Button variant="soft" onClick={() => void updateAll()} disabled={running}>{running ? "Working ..." : "Update all"}</Button></div>
    {(running || job?.status === "done" || message) && <div className="job-strip" role="status">
      {(running || job?.status === "done") && <div className="refresh-track" role="progressbar" aria-label={job?.label || "Progress"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}><div className="refresh-fill" style={{ width: `${running && job.total === 0 ? 4 : percent}%` }} /></div>}
      <span className="mono">{message ?? detail}</span>
    </div>}
    {adding && <AddProjectDialog onClose={() => setAdding(false)} onStarted={() => onStarted({ status: "running", label: "Reading documents", done: 0, total: 0, error: null })} />}
  </>;
}

function ProjectsTab({ snapshot, onView, onRefresh, running }: { snapshot: DashboardSnapshot; onView: (project: string) => void; onRefresh: () => Promise<unknown>; running: boolean }) {
  return <ScrollArea className="data-page"><div className="page-heading"><div><h1>Projects in memory</h1><p>Chart plates summarize live memory counts. Select one to narrow graph without changing stored memories.</p></div><div className="page-total mono">{snapshot.projects.length.toString().padStart(2, "0")} projects</div></div><div className="project-grid">{snapshot.projects.map((project) => <ProjectCardView key={project.name} project={project} vault={snapshot.vault} onRefresh={onRefresh} running={running} onView={() => onView(project.name)} />)}</div></ScrollArea>;
}

function ControlReadout({ label, value, tone = "" }: { label: string; value: ReactNode; tone?: string }) {
  return <div className="control-readout"><span>{label}</span><strong className={tone}>{value}</strong></div>;
}

function ControlTab({ snapshot, onRefresh, refreshing, running, onStarted }: { snapshot: DashboardSnapshot; onRefresh: () => void; refreshing: boolean; running: boolean; onStarted: (job: JobStatus) => void }) {
  const { qdrant, docker, chronicle_processes } = snapshot.control;
  return <ScrollArea className="data-page"><div className="page-heading"><div><h1>Local control room</h1><p>Instrument readouts from Qdrant, Docker, and active <span className="mono">uv run chronicle</span> sessions.</p></div><Button variant="soft" onClick={onRefresh}>{refreshing ? "Sampling..." : "Refresh sample"}</Button></div><div className="control-grid"><Card className="control-plate"><CardHeader><h2>{qdrant.collection}</h2></CardHeader><CardContent><div className="readout-grid"><ControlReadout label="points" value={qdrant.point_count?.toLocaleString() ?? "—"} /><ControlReadout label="client check" value={qdrant.healthy ? "HEALTHY" : "OFFLINE"} tone={qdrant.healthy ? "good" : "bad"} /></div>{qdrant.error && <p className="control-note">{qdrant.error}</p>}</CardContent></Card><Card className="control-plate"><CardHeader><h2>{docker.name || "container not found"}</h2></CardHeader><CardContent><div className="readout-grid three"><ControlReadout label="health" value={docker.health} tone={docker.available ? "good" : "bad"} /><ControlReadout label="cpu" value={docker.cpu || "—"} /><ControlReadout label="memory" value={docker.memory || "—"} /></div></CardContent></Card></div><Card className="control-plate process-plate"><CardHeader><h2>Active <span className="mono">uv run chronicle</span> sessions</h2></CardHeader><CardContent>{chronicle_processes.length === 0 ? <p className="control-note">No matching process found, or process listing unavailable.</p> : <div className="process-list">{chronicle_processes.map((process) => <div key={process.pid} className="process-row"><span className="process-pid mono">PID {process.pid}</span><span className="mono">{process.cpu_percent}% CPU</span><span className="mono">{process.rss_kb.toLocaleString()} KB</span><span className="process-command mono">{process.command}</span></div>)}</div>}</CardContent></Card><VaultControls vault={snapshot.vault} running={running} onStarted={onStarted} /></ScrollArea>;
}

function formatTimestamp(value: string | null | undefined) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function CaseField({ label, value }: { label: string; value: string }) {
  return <div className="case-field"><span className="case-field-label">{label}</span><span className="case-field-value mono">{value}</span></div>;
}

function NodeReference({ label, targetId, node, onSelect, text }: { label: string; targetId: string; node?: GraphNode; onSelect: (node: GraphNode) => void; text: string }) {
  return <div className="case-reference"><span className="case-field-label">{label}</span>{node ? <Button variant="ghost" className="case-link" onClick={() => onSelect(node)} aria-label={`Open ${label} ${targetId}`}>{text} {truncate(targetId, 24)}</Button> : <span className="case-reference-missing mono">{text} {truncate(targetId, 24)} · not in current view</span>}</div>;
}

function MemoryCasePlate({ selected, snapshot, onSelect, onClose, onRefresh, onError }: { selected: GraphNode; snapshot: DashboardSnapshot; onSelect: (node: GraphNode) => void; onClose: () => void; onRefresh: () => Promise<DashboardSnapshot | null>; onError: (message: string) => void }) {
  const [action, setAction] = useState<string | null>(null);
  const [draftContent, setDraftContent] = useState(selected.content);
  const nodeById = useMemo(() => new Map(snapshot.graph.nodes.map((node) => [node.id, node])), [snapshot.graph.nodes]);
  const predecessor = selected.supersedes ? nodeById.get(selected.supersedes) : undefined;
  const successors = useMemo(() => snapshot.graph.nodes.filter((node) => node.supersedes === selected.id), [selected.id, snapshot.graph.nodes]);
  const hasConfidence = selected.confidence !== null && selected.confidence !== undefined;
  const hasProvenance = Boolean(selected.source || selected.episode_title || hasConfidence || selected.extraction_method);
  const hasTemporal = Boolean(selected.created_at || selected.valid_at || selected.invalid_at);

  useEffect(() => { setDraftContent(selected.content); }, [selected.id, selected.content]);

  async function runAction(tool: string, args: Record<string, unknown> = {}, closeAfter = false) {
    setAction(tool);
    try {
      await callTool(tool, { memory_id: selected.id, ...args });
      const refreshed = await onRefresh();
      if (closeAfter && refreshed) onClose();
    } catch (reason) {
      onError(reason instanceof Error ? reason.message : "Memory action failed");
    } finally {
      setAction(null);
    }
  }

  return <div className="selected-memory"><Card className="case-plate"><CardHeader className="case-head"><div className="case-header"><div><h2>{selected.type}</h2></div><button className="close-button" onClick={onClose} aria-label="Close selected memory">×</button></div><div className="case-meta mono">{selected.project} · {selected.status}</div></CardHeader><CardContent className="case-body"><div className="case-content">{selected.content}</div>{selected.slug && <div className="case-slug mono">slug: {selected.slug}</div>}<div className="case-sections">
    {hasProvenance && <section className="case-section"><div className="plate-label">provenance</div><div className="case-fields">{selected.source && <CaseField label="source" value={selected.source} />}{selected.episode_title && <CaseField label="episode" value={selected.episode_title} />}{hasConfidence && <CaseField label="confidence" value={selected.confidence!.toFixed(2)} />}{selected.extraction_method && <CaseField label="method" value={selected.extraction_method} />}</div></section>}
    {hasTemporal && <section className="case-section"><div className="plate-label">temporal</div><div className="case-fields">{selected.created_at && <CaseField label="created" value={formatTimestamp(selected.created_at) || selected.created_at} />}{selected.valid_at && <CaseField label="valid from" value={formatTimestamp(selected.valid_at) || selected.valid_at} />}{selected.invalid_at && <CaseField label="invalid at" value={formatTimestamp(selected.invalid_at) || selected.invalid_at} />}</div></section>}
    {(selected.supersedes || successors.length > 0) && <section className="case-section"><div className="plate-label">history</div><div className="case-fields">{selected.supersedes && <NodeReference label="predecessor" targetId={selected.supersedes} node={predecessor} onSelect={onSelect} text="superseded" />}{successors.map((node) => <NodeReference key={node.id} label="successor" targetId={node.id} node={node} onSelect={onSelect} text="replaced by" />)}</div></section>}
    {selected.relations && selected.relations.length > 0 && <section className="case-section"><div className="plate-label">relations</div><div className="case-fields">{selected.relations.map((relation, index) => <NodeReference key={`${relation.type}-${relation.target}-${index}`} label={relation.type} targetId={relation.target} node={nodeById.get(relation.target)} onSelect={onSelect} text="open" />)}</div></section>}
    {selected.role === "core" && <section className="case-section case-editor"><div className="plate-label">core editor</div><textarea className="case-editor-textarea" value={draftContent} onChange={(event) => setDraftContent(event.target.value)} aria-label="Core memory content" /><Button variant="solid" onClick={() => void runAction("memory_edit", { content: draftContent })} disabled={action !== null}>{action === "memory_edit" ? "Saving..." : "Save"}</Button></section>}
    <section className="case-section case-actions"><div className="plate-label">correction</div><div className="case-action-buttons"><Button variant="soft" onClick={() => void runAction("memory_confirm", { confidence: 1.0 })} disabled={action !== null}>{action === "memory_confirm" ? "Confirming..." : "Confirm"}</Button><Button variant="ghost" onClick={() => void runAction("memory_retract", {}, true)} disabled={action !== null}>{action === "memory_retract" ? "Retracting..." : "Retract"}</Button>{selected.status !== "superseded" && <Button variant="ghost" onClick={() => void runAction("memory_mark_wrong")} disabled={action !== null}>{action === "memory_mark_wrong" ? "Marking..." : "Mark wrong"}</Button>}</div></section>
  </div></CardContent></Card></div>;
}

function ScopeCasePlate({ scope, onClose, onRefresh, onError, onMoved }: { scope: ScopeNode; onClose: () => void; onRefresh: () => Promise<DashboardSnapshot | null>; onError: (message: string) => void; onMoved: (newPath: string) => void }) {
  const [content, setContent] = useState<string>("");
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [newParent, setNewParent] = useState("");
  const [moving, setMoving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoaded(false);
    setContent("");
    callTool<{ content: string } | null>("memory_get_document", { slug: scope.path, scope_path: scope.path })
      .then((doc) => { if (!cancelled) { setContent(doc?.content ?? ""); setLoaded(true); } })
      .catch(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [scope.path]);

  async function saveCore() {
    setSaving(true);
    try {
      await callTool("memory_set_document", { slug: scope.path, content, type: "overview", scope_path: scope.path });
      await onRefresh();
    } catch (reason) {
      onError(reason instanceof Error ? reason.message : "Saving scope core failed");
    } finally {
      setSaving(false);
    }
  }

  async function move() {
    setMoving(true);
    try {
      const result = await callTool<{ path: string }>("memory_scope_reparent", {
        path: scope.path,
        new_parent_path: newParent.trim() || null,
      });
      await onRefresh();
      onMoved(result.path);
    } catch (reason) {
      onError(reason instanceof Error ? reason.message : "Moving scope failed");
    } finally {
      setMoving(false);
    }
  }

  return <div className="selected-memory"><Card className="case-plate"><CardHeader className="case-head"><div className="case-header"><div><h2>{scope.name}</h2></div><button className="close-button" onClick={onClose} aria-label="Close selected scope">×</button></div><div className="case-meta mono">{scope.path} · {scope.child_count} {scope.child_count === 1 ? "child" : "children"}{scope.linked_doc_count > 0 ? ` · ${scope.linked_doc_count} linked doc${scope.linked_doc_count === 1 ? "" : "s"}` : ""}</div></CardHeader><CardContent className="case-body"><div className="case-sections">
    <section className="case-section case-editor"><div className="plate-label">scope core</div>{loaded ? <textarea className="case-editor-textarea" value={content} onChange={(event) => setContent(event.target.value)} aria-label="Scope core content" placeholder="No core set for this scope yet." /> : <p className="control-note">Loading…</p>}<Button variant="solid" onClick={() => void saveCore()} disabled={saving || !loaded}>{saving ? "Saving..." : "Save"}</Button></section>
    <section className="case-section"><div className="plate-label">reorganize</div><div className="case-fields"><div className="case-field"><span className="case-field-label">move under</span><Input value={newParent} onChange={(event) => setNewParent(event.target.value)} placeholder="e.g. work (blank = root)" aria-label="New parent scope path" /></div></div><Button variant="soft" onClick={() => void move()} disabled={moving}>{moving ? "Moving..." : "Move"}</Button></section>
  </div></CardContent></Card></div>;
}

export default function App() {
  const [route, setRoute] = useState(readRoute);
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [selectedScope, setSelectedScope] = useState<ScopeNode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [pollKey, setPollKey] = useState(0);

  function jobStarted(next: JobStatus) {
    setJob(next);
    setPollKey((key) => key + 1);
    if (next.status !== "running") void refresh(true);
  }

  async function refresh(freshControl = false): Promise<DashboardSnapshot | null> {
    setRefreshing(true);
    setError(null);
    try {
      const next = await callTool<DashboardSnapshot>("memory_dashboard_snapshot", freshControl ? { fresh_control: true } : {});
      setSnapshot(next);
      setSelected((current) => current ? next.graph.nodes.find((node) => node.id === current.id) || current : current);
      setSelectedScope((current) => current ? next.graph.scopes.find((scope) => scope.path === current.path) || current : current);
      return next;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Dashboard request failed");
      return null;
    } finally { setRefreshing(false); }
  }

  useEffect(() => { const onPopState = () => { setRoute(readRoute()); setSelected(null); }; window.addEventListener("popstate", onPopState); return () => window.removeEventListener("popstate", onPopState); }, []);
  useEffect(() => { void refresh(); }, []);

  return <main className="app-shell"><header className="topbar"><button className="brand" onClick={() => navigate("graph")} aria-label="Open all memory graph"><span className="brand-mark">✦</span><span>chronicle</span><small>memory field</small></button><nav className="tab-nav" aria-label="Dashboard sections">{(["graph", "projects", "control"] as Tab[]).map((tab) => <TabButton key={tab} active={route.tab === tab} onClick={() => navigate(tab, tab === "graph" ? route.project : null)}>{tab}<span>{tab === "graph" ? snapshot?.graph.nodes.length ?? "—" : tab === "projects" ? snapshot?.projects.length ?? "—" : ""}</span></TabButton>)}</nav><div className="topbar-end"><ProjectActions onFinished={() => void refresh(true)} job={job} onJobChange={setJob} pollKey={pollKey} onStarted={jobStarted} /><div className="endpoint-status"><i className={error ? "status-light bad" : "status-light"} />local / <span className="mono">127.0.0.1</span></div></div></header>{error && <div className="app-alert"><span><b>MCP unavailable:</b> {error}</span><Button variant="soft" onClick={() => void refresh()}>Retry</Button></div>}{!snapshot && !error && <div className="loading-state mono">loading memory field ...</div>}{snapshot && route.tab === "graph" && <GraphTab snapshot={snapshot} project={route.project} selectedId={selected?.id ?? null} onSelect={(node) => { setSelectedScope(null); setSelected(node); }} onSelectScope={(scope) => { setSelected(null); setSelectedScope(scope); }} />}{snapshot && route.tab === "projects" && <ProjectsTab snapshot={snapshot} onRefresh={refresh} running={job?.status === "running"} onView={(project) => navigate("graph", project)} />}{snapshot && route.tab === "control" && <ControlTab snapshot={snapshot} onRefresh={() => void refresh(true)} refreshing={refreshing} running={job?.status === "running"} onStarted={jobStarted} />}{selected && snapshot && <MemoryCasePlate selected={selected} snapshot={snapshot} onSelect={setSelected} onClose={() => setSelected(null)} onRefresh={refresh} onError={setError} />}{selectedScope && <ScopeCasePlate scope={selectedScope} onClose={() => setSelectedScope(null)} onRefresh={refresh} onError={setError} onMoved={(newPath) => setSelectedScope((current) => current ? { ...current, path: newPath } : current)} />}</main>;
}

function TabButton({ active, children, onClick }: { active: boolean; children: ReactNode; onClick: () => void }) {
  return <button className={`tab-button ${active ? "active" : ""}`} onClick={onClick}>{children}</button>;
}
