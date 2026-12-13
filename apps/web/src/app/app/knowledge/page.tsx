'use client';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Upload, FileText, Trash2, Search, BookOpen, Plus, Loader2 } from 'lucide-react';
import { authFetch, getCurrentSession } from '@/lib/api';
import { timeAgo } from '@/lib/format';
import { Modal } from '@/components/ui/modal';
import { useToasts } from '@/components/ui/toast';
import { SkeletonCard } from '@/components/ui/skeleton';

const ACCEPTED = '.txt,.md,.csv,.json,.pdf,.docx';

export default function AppKnowledgeBasePage() {
  const [documents, setDocuments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState<any>(null);
  const [properties, setProperties] = useState<any[]>([]);
  const [selectedPropertyId, setSelectedPropertyId] = useState<string>('');
  const [search, setSearch] = useState('');
  const { toast, Toasts } = useToasts();
  const fileInput = useRef<HTMLInputElement>(null);
  const [uploadingFile, setUploadingFile] = useState(false);

  // Add Knowledge Modal state
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [docTitle, setDocTitle] = useState('');
  const [docContent, setDocContent] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // View Document Modal state
  const [viewingDoc, setViewingDoc] = useState<any | null>(null);
  const [viewLoading, setViewLoading] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<any | null>(null);

  const showToast = (msg: string, tone: 'success' | 'error' = 'success') => toast(msg, tone);

  const openDocument = async (doc: any) => {
    setViewingDoc({ ...doc, content: null });
    setViewLoading(true);
    try {
      const res = await authFetch(`/api/v1/knowledge/documents/${doc.id}`);
      if (!res.ok) throw new Error();
      const full = await res.json();
      setViewingDoc(full);
    } catch {
      setViewingDoc(null);
      showToast('Couldn’t open that document.', 'error');
    } finally {
      setViewLoading(false);
    }
  };

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const sess = await getCurrentSession();
      setSession(sess);
      if (sess?.organization_id) {
        const [docsRes, propsRes] = await Promise.all([
          authFetch(`/api/v1/knowledge/documents?organization_id=${sess.organization_id}`),
          authFetch(`/api/v1/properties?organization_id=${sess.organization_id}`)
        ]);

        if (docsRes.ok) {
          const docsData = await docsRes.json();
          setDocuments(Array.isArray(docsData) ? docsData : []);
        }

        if (propsRes.ok) {
          const propsData = await propsRes.json();
          const pList = Array.isArray(propsData) ? propsData : [];
          setProperties(pList);
          if (pList.length > 0) {
            setSelectedPropertyId(prev => prev || pList[0].id);
          }
        }
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !session?.organization_id) return;
    if (!selectedPropertyId) {
      showToast('Add a property first — documents belong to a property.', 'error');
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      showToast('That file is larger than 10 MB.', 'error');
      return;
    }
    setUploadingFile(true);
    try {
      const form = new FormData();
      form.append('organization_id', session.organization_id);
      form.append('property_id', selectedPropertyId);
      form.append('title', file.name.replace(/\.[^.]+$/, ''));
      form.append('file', file);
      const res = await authFetch('/api/v1/knowledge/documents/upload', { method: 'POST', body: form });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Upload failed.');
      if (data.status === 'FAILED') {
        showToast(`“${file.name}” was saved but couldn’t be indexed. Try uploading it again.`, 'error');
      } else {
        showToast(`“${file.name}” added to the knowledge base`);
      }
      setIsAddModalOpen(false);
      await loadData();
    } catch (err: any) {
      showToast(err.message || 'Upload failed.', 'error');
    } finally {
      setUploadingFile(false);
    }
  };

  const createDocument = async (title: string, content: string, type: string = 'txt') => {
    if (!session?.organization_id || !title.trim() || !content.trim()) return;
    if (!selectedPropertyId) {
      showToast('Add a property first — documents belong to a property.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      const res = await authFetch('/api/v1/knowledge/documents', {
        method: 'POST',
        body: JSON.stringify({
          organization_id: session.organization_id,
          property_id: selectedPropertyId,
          title,
          content,
          document_type: type
        })
      });

      if (res.ok) {
        showToast(`“${title}” added to the knowledge base`);
        setIsAddModalOpen(false);
        setDocTitle('');
        setDocContent('');
        await loadData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(typeof err.detail === 'string' ? err.detail : 'Couldn’t add the document.', 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleRemoveDoc = async (id: string, title: string) => {
    try {
      const res = await authFetch(`/api/v1/knowledge/documents/${id}`, {
        method: 'DELETE'
      });
      if (res.ok) {
        setDocuments(prev => prev.filter(d => d.id !== id));
        showToast(`“${title}” removed`);
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || (err.error && err.error.message) || 'Couldn’t remove the document.', 'error');
      }
    } catch {
      showToast('Couldn’t remove the document.', 'error');
    }
  };

  const filteredDocs = documents.filter(d =>
    (d.title || '').toLowerCase().includes(search.toLowerCase()) ||
    (d.preview || '').toLowerCase().includes(search.toLowerCase())
  );

  const propertyName = (id?: string) => properties.find((p) => p.id === id)?.name;

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <Toasts />
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="yc-page-title">Knowledge base</h1>
          <p className="yc-page-subtitle">Policies, menus, guides and FAQs your AI concierge answers from.</p>
        </div>
        <button onClick={() => setIsAddModalOpen(true)} className="yc-btn-primary shrink-0">
          <Plus className="h-3.5 w-3.5" /> Add document
        </button>
      </div>

      <div className="flex items-center justify-between gap-4">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
          <input type="text" placeholder="Search documents…" aria-label="Search documents" value={search} onChange={(e) => setSearch(e.target.value)} className="yc-input h-9 pl-9" />
        </div>
        <span className="shrink-0 text-sm text-zinc-500">
          {filteredDocs.length} {filteredDocs.length === 1 ? 'document' : 'documents'}
        </span>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <SkeletonCard key={i} />)}</div>
      ) : filteredDocs.length === 0 ? (
        <div className="yc-card-static flex flex-col items-center px-6 py-16 text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-white text-zinc-500 shadow-card"><BookOpen className="h-5 w-5" /></div>
          <h3 className="mt-4 text-sm font-semibold text-zinc-900">{search ? 'No matching documents' : 'Teach your concierge about your hotel'}</h3>
          <p className="mt-1 max-w-sm text-sm text-zinc-500">
            {search ? 'Try a different search.' : 'Upload policies, dining hours, house rules or FAQs. The AI answers guests only from what you add here.'}
          </p>
          {!search && (
            <button onClick={() => setIsAddModalOpen(true)} className="yc-btn-primary mt-5"><Plus className="h-3.5 w-3.5" /> Add your first document</button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredDocs.map((doc) => {
            const status = (doc.status || 'INDEXED').toUpperCase();
            const ready = status === 'INDEXED' || status === 'READY';
            const failed = status === 'FAILED' || status === 'ERROR';
            return (
              <div key={doc.id} className="yc-card group flex flex-col">
                <button onClick={() => openDocument(doc)} className="flex flex-1 flex-col p-5 text-left">
                  <div className="flex items-center gap-2.5">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-zinc-100 text-zinc-500 ring-1 ring-inset ring-zinc-200/70">
                      <FileText className="h-4 w-4" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <h3 className="truncate text-sm font-semibold text-zinc-950">{doc.title}</h3>
                      <p className="text-xs uppercase text-zinc-400">{doc.document_type || doc.type || 'txt'}</p>
                    </div>
                    <span className={ready ? 'yc-badge-emerald' : failed ? 'yc-badge-rose' : 'yc-badge-amber'}>{ready ? 'Ready' : failed ? 'Failed' : 'Processing'}</span>
                  </div>
                  <p className="mt-3 line-clamp-3 text-[13px] leading-relaxed text-zinc-600">{doc.preview || <span className="italic text-zinc-400">No text content</span>}</p>
                </button>
                <div className="flex items-center justify-between border-t border-zinc-100 px-5 py-2.5 text-xs text-zinc-500">
                  <span className="truncate">{[propertyName(doc.property_id), timeAgo(doc.created_at)].filter(Boolean).join(' · ')}</span>
                  <button
                    onClick={() => setConfirmDelete(doc)}
                    className="rounded-md p-1.5 text-zinc-400 opacity-0 transition hover:bg-rose-50 hover:text-rose-600 focus:opacity-100 group-hover:opacity-100"
                    aria-label={`Delete ${doc.title}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <Modal
        open={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        title="Add a document"
        description="Upload a file or paste text. Your concierge can use it within seconds."
        footer={
          <>
            <button type="button" onClick={() => setIsAddModalOpen(false)} className="yc-btn-secondary">Cancel</button>
            <button
              type="button"
              disabled={submitting || !selectedPropertyId || !docTitle.trim() || !docContent.trim()}
              onClick={() => createDocument(docTitle, docContent, 'txt')}
              className="yc-btn-primary"
            >
              {submitting ? 'Adding…' : 'Add text'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          {properties.length > 1 && (
            <div>
              <label htmlFor="k-property" className="yc-label">Property</label>
              <select id="k-property" value={selectedPropertyId} onChange={(e) => setSelectedPropertyId(e.target.value)} className="yc-input">
                {properties.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            onClick={() => fileInput.current?.click()}
            disabled={uploadingFile || !selectedPropertyId}
            className="flex w-full flex-col items-center rounded-xl border border-dashed border-zinc-300 bg-zinc-50/60 px-4 py-6 text-center transition-colors hover:border-brand-400 hover:bg-brand-50/30"
          >
            {uploadingFile ? <Loader2 className="h-5 w-5 animate-spin text-zinc-400" /> : <Upload className="h-5 w-5 text-zinc-400" />}
            <span className="mt-2 text-sm font-medium text-zinc-900">{uploadingFile ? 'Uploading…' : 'Choose a file'}</span>
            <span className="mt-0.5 text-xs text-zinc-500">PDF, Word, TXT, Markdown, CSV or JSON · up to 10 MB</span>
          </button>
          <input ref={fileInput} type="file" accept={ACCEPTED} onChange={handleFileUpload} className="hidden" />

          <div className="flex items-center gap-3 text-xs text-zinc-400">
            <span className="h-px flex-1 bg-zinc-200" /> or paste text <span className="h-px flex-1 bg-zinc-200" />
          </div>

          <div>
            <label htmlFor="k-title" className="yc-label">Title</label>
            <input id="k-title" type="text" value={docTitle} onChange={(e) => setDocTitle(e.target.value)} placeholder="e.g. Dining hours & room service" className="yc-input" />
          </div>
          <div>
            <label htmlFor="k-content" className="yc-label">Content</label>
            <textarea id="k-content" rows={5} value={docContent} onChange={(e) => setDocContent(e.target.value)} placeholder="Policies, timings, menus, FAQs…" className="yc-input resize-y" />
          </div>
        </div>
      </Modal>

      <Modal open={!!viewingDoc} onClose={() => setViewingDoc(null)} title={viewingDoc?.title || ''} description={viewingDoc ? (viewingDoc.document_type || 'txt').toUpperCase() : undefined}>
        {viewLoading || viewingDoc?.content == null ? (
          <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-zinc-400" /></div>
        ) : (
          <div className="max-h-[55vh] overflow-y-auto whitespace-pre-wrap rounded-lg bg-zinc-50 p-4 text-sm leading-relaxed text-zinc-800 ring-1 ring-inset ring-zinc-200/70">
            {viewingDoc.content || 'This document has no text content.'}
          </div>
        )}
      </Modal>

      <Modal
        open={!!confirmDelete}
        onClose={() => setConfirmDelete(null)}
        title="Delete this document?"
        description={confirmDelete ? `“${confirmDelete.title}” will be removed and your concierge will stop using it.` : undefined}
        footer={
          <>
            <button onClick={() => setConfirmDelete(null)} className="yc-btn-secondary">Cancel</button>
            <button
              onClick={() => {
                const d = confirmDelete;
                setConfirmDelete(null);
                if (d) handleRemoveDoc(d.id, d.title);
              }}
              className="yc-btn-danger"
            >
              Delete
            </button>
          </>
        }
      >
        <p className="text-sm text-zinc-600">This can’t be undone.</p>
      </Modal>
    </div>
  );
}
