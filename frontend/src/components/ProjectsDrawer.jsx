import { useState } from 'react'
import { formatInr, resolveMediaUrl } from '../api'

export default function ProjectsDrawer({
  open,
  projects,
  activeProjectId,
  loading,
  onClose,
  onSelectProject,
  onRenameProject,
  onDeleteProject,
  onStartNew,
}) {
  const [editingId, setEditingId] = useState(null)
  const [draftName, setDraftName] = useState('')

  if (!open) return null

  const startRename = (project) => {
    setEditingId(project.id)
    setDraftName(project.name)
  }

  const commitRename = async (projectId) => {
    const trimmed = draftName.trim()
    if (trimmed) {
      await onRenameProject(projectId, trimmed)
    }
    setEditingId(null)
  }

  return (
    <div className="drawer-backdrop" onClick={onClose} role="presentation">
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Saved renovation projects"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="drawer__header">
          <div>
            <h2 className="drawer__title">My Projects</h2>
            <p className="drawer__subtitle">Resume or manage saved renovations</p>
          </div>
          <button
            type="button"
            className="btn btn--outline btn--sm"
            onClick={onClose}
            aria-label="Close projects drawer"
          >
            Close
          </button>
        </div>

        <div className="drawer__actions">
          <button type="button" className="btn btn--primary btn--full" onClick={onStartNew}>
            + Start New Renovation
          </button>
        </div>

        <div className="drawer__list">
          {loading ? <p className="drawer__empty">Loading saved projects...</p> : null}
          {!loading && projects.length === 0 ? (
            <p className="drawer__empty">
              No saved projects yet. Upload a house exterior photo to create your first project.
            </p>
          ) : null}

          {projects.map((item) => {
            const isActive = item.id === activeProjectId
            const thumb = resolveMediaUrl(item.renovated_image_url || item.original_image_url)
            return (
              <div
                key={item.id}
                className={`project-row${isActive ? ' is-active' : ''}`}
              >
                <img
                  src={thumb}
                  alt={item.name}
                  className="project-row__thumb"
                />
                <div className="project-row__body">
                  {editingId === item.id ? (
                    <div className="project-row__rename">
                      <input
                        type="text"
                        value={draftName}
                        onChange={(event) => setDraftName(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') commitRename(item.id)
                          if (event.key === 'Escape') setEditingId(null)
                        }}
                        className="input input--sm"
                        autoFocus
                      />
                      <button
                        type="button"
                        className="btn btn--primary btn--sm"
                        onClick={() => commitRename(item.id)}
                      >
                        Save
                      </button>
                    </div>
                  ) : (
                    <h3 className="project-row__name">{item.name}</h3>
                  )}
                  <p className="project-row__meta">
                    Step {item.current_step} of 8
                    {item.grand_total_inr ? ` · ${formatInr(item.grand_total_inr)}` : ''}
                  </p>
                  <div className="project-row__btns">
                    <button
                      type="button"
                      className="btn btn--outline btn--xs"
                      onClick={() => onSelectProject(item.id)}
                    >
                      {isActive ? 'Current' : 'Open'}
                    </button>
                    <button
                      type="button"
                      className="btn btn--ghost btn--xs"
                      onClick={() => startRename(item)}
                    >
                      Rename
                    </button>
                    <button
                      type="button"
                      className="btn btn--ghost-danger btn--xs"
                      onClick={() => onDeleteProject(item.id)}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </aside>
    </div>
  )
}
