import { useState } from 'react'
import { formatInr, getReportDownloadUrl, resolveMediaUrl } from '../api'
import BeforeAfterSlider from './BeforeAfterSlider'
import MaskEditorModal from './MaskEditorModal'

/* ---------- Step 2: AI Architectural Analysis ---------- */

export function AnalysisStep({
  project,
  busy,
  onUpdateCalibration,
  onReanalyze,
  onToggleComponent,
  onSaveMask,
  onNext,
}) {
  const [viewOverlay, setViewOverlay] = useState(true)
  const [widthDraft, setWidthDraft] = useState(String(project.reference_width_ft || 35))
  const [editingComp, setEditingComp] = useState(null)

  const overlayUrl = project.segmentation_overlay_url
    ? `${resolveMediaUrl(project.segmentation_overlay_url)}?t=${encodeURIComponent(project.updated_at)}`
    : ''
  const imageUrl =
    viewOverlay && overlayUrl ? overlayUrl : resolveMediaUrl(project.original_image_url)

  const engineLabel =
    project.segmentation_engine === 'segformer_ade20k_cv'
      ? 'SegFormer ADE20K + OpenCV Pipeline'
      : 'OpenCV Structural CV Pipeline'

  return (
    <section className="wizard-stage" aria-labelledby="step2-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 2 · Computer Vision Segmentation</p>
        <h1 id="step2-title" className="wizard-intro__title">
          Architectural Component Detection
        </h1>
        <p className="wizard-intro__subtitle">
          Detected walls, roofs, parapets, windows, grills, doors, pillars, balconies,
          railings, and gates. Use &ldquo;Correct Region&rdquo; on any item to paint or adjust masks manually.
        </p>
      </div>

      <div className="panel-card">
        <div className="panel-toolbar">
          <span className="engine-badge">{engineLabel}</span>
          <div className="segmented" role="group" aria-label="Image view toggle">
            <button
              type="button"
              className={`segmented__btn${viewOverlay ? ' is-active' : ''}`}
              onClick={() => setViewOverlay(true)}
            >
              Segmentation Overlay
            </button>
            <button
              type="button"
              className={`segmented__btn${!viewOverlay ? ' is-active' : ''}`}
              onClick={() => setViewOverlay(false)}
            >
              Original Photo
            </button>
          </div>
        </div>

        <div className="preview-frame">
          <img
            src={imageUrl}
            alt="Architectural segmentation analysis"
            className="preview-frame__image"
          />
        </div>

        <div className="calibration-bar">
          <div className="calibration-bar__field">
            <label htmlFor="facade-width-input" className="field-label">
              Estimated House Facade Width (ft)
            </label>
            <div className="calibration-bar__controls">
              <input
                id="facade-width-input"
                type="number"
                min="10"
                max="200"
                step="1"
                value={widthDraft}
                onChange={(event) => setWidthDraft(event.target.value)}
                className="input input--sm"
              />
              <button
                type="button"
                className="btn btn--outline btn--sm"
                disabled={busy}
                onClick={() => onUpdateCalibration(Number(widthDraft) || 35)}
              >
                Update Scale
              </button>
            </div>
          </div>

          <button
            type="button"
            className="btn btn--ghost btn--sm"
            disabled={busy}
            onClick={onReanalyze}
          >
            Re-run CV Segmentation
          </button>
        </div>

        <div className="components-grid">
          {project.detected_components.map((comp) => {
            const swatch = `rgb(${comp.color_rgb.join(',')})`
            return (
              <div
                key={comp.component}
                className={`comp-card${comp.detected ? '' : ' is-undetected'}`}
              >
                <div className="comp-card__top">
                  <div className="comp-card__title-wrap">
                    <span className="comp-swatch" style={{ background: swatch }} />
                    <h2 className="comp-card__title">{comp.label}</h2>
                  </div>
                  <label className="toggle-label">
                    <input
                      type="checkbox"
                      checked={comp.enabled}
                      disabled={!comp.detected || busy}
                      onChange={(event) =>
                        onToggleComponent(comp.component, event.target.checked)
                      }
                    />
                    <span>Include</span>
                  </label>
                </div>

                {comp.detected ? (
                  <dl className="comp-stats">
                    <div>
                      <dt>Area ({comp.is_approximate ? 'Approx.' : 'Manual'})</dt>
                      <dd>{comp.estimated_area_sqft.toLocaleString('en-IN')} sq.ft</dd>
                    </div>
                    <div>
                      <dt>{comp.linear_length_ft ? 'Span' : 'Share'}</dt>
                      <dd>
                        {comp.linear_length_ft
                          ? `~${comp.linear_length_ft} Rft`
                          : `${comp.area_percentage}%`}
                      </dd>
                    </div>
                    <div>
                      <dt>Regions</dt>
                      <dd>{comp.instance_count}</dd>
                    </div>
                    <div>
                      <dt>{comp.manually_edited ? 'Mask' : 'Confidence'}</dt>
                      <dd>
                        {comp.manually_edited
                          ? 'User Edited'
                          : `${Math.round(comp.confidence * 100)}%`}
                      </dd>
                    </div>
                  </dl>
                ) : (
                  <p className="comp-card__empty">Not detected automatically — mark manually if visible</p>
                )}

                <div className="comp-card__actions">
                  <button
                    type="button"
                    className="btn btn--outline btn--xs"
                    disabled={busy}
                    onClick={() => setEditingComp(comp)}
                  >
                    {comp.detected ? 'Correct Region' : '+ Mark Region'}
                  </button>
                </div>
              </div>
            )
          })}
        </div>

        <div className="step-footer">
          <span className="step-footer__hint">
            All pixel-derived dimensions are approximate and can be refined here or in Step 6.
          </span>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy}
            onClick={onNext}
          >
            Choose Styles &amp; Materials →
          </button>
        </div>
      </div>

      {editingComp ? (
        <MaskEditorModal
          component={editingComp}
          originalImageUrl={project.original_image_url}
          dimensions={project.original_dimensions}
          busy={busy}
          onClose={() => setEditingComp(null)}
          onSaveMask={async (compKey, maskPngBase64) => {
            await onSaveMask(compKey, maskPngBase64)
            setEditingComp(null)
          }}
        />
      ) : null}
    </section>
  )
}

/* ---------- Step 3: Style, Scope, Color & Material Selection ---------- */

export function PreferencesStep({
  project,
  catalog,
  busy,
  onBack,
  onSaveAndGenerate,
}) {
  const [prefs, setPrefs] = useState(() => project.preferences)

  if (!catalog || !prefs) return null

  const applyStylePreset = (style) => {
    const nextComponents = { ...prefs.components }
    for (const [key, cfg] of Object.entries(style.defaults)) {
      const existing = nextComponents[key] || { enabled: true }
      nextComponents[key] = {
        ...existing,
        material_id: cfg.material_id,
        color_hex: cfg.color_hex,
        finish: cfg.finish,
      }
    }
    setPrefs({ ...prefs, style_id: style.id, components: nextComponents })
  }

  const updateComponentPref = (compKey, patch) => {
    setPrefs({
      ...prefs,
      components: {
        ...prefs.components,
        [compKey]: {
          ...prefs.components[compKey],
          ...patch,
        },
      },
    })
  }

  return (
    <section className="wizard-stage" aria-labelledby="step3-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 3 · Architectural Renovation Design</p>
        <h1 id="step3-title" className="wizard-intro__title">
          Renovation Scope, Style &amp; Materials
        </h1>
        <p className="wizard-intro__subtitle">
          Choose light, moderate, or extensive architectural upgrades and assign materials,
          colors, and finishes to each detected exterior component.
        </p>
      </div>

      <div className="panel-card">
        <div className="section-block">
          <h2 className="section-heading">1. Renovation Scope</h2>
          <div className="scopes-grid">
            {(catalog.scopes || []).map((scope) => {
              const selected = (prefs.renovation_scope || 'moderate') === scope.id
              return (
                <button
                  key={scope.id}
                  type="button"
                  className={`style-card${selected ? ' is-selected' : ''}`}
                  onClick={() => setPrefs({ ...prefs, renovation_scope: scope.id })}
                >
                  <span className="style-card__name">{scope.name}</span>
                  <span className="style-card__desc">{scope.description}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="section-block">
          <h2 className="section-heading">2. Architectural Style Preset</h2>
          <div className="styles-grid">
            {catalog.styles.map((style) => {
              const selected = prefs.style_id === style.id
              return (
                <button
                  key={style.id}
                  type="button"
                  className={`style-card${selected ? ' is-selected' : ''}`}
                  onClick={() => applyStylePreset(style)}
                >
                  <span className="style-card__name">{style.name}</span>
                  <span className="style-card__desc">{style.description}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="section-block">
          <h2 className="section-heading">3. Component-Wise Materials &amp; Colors</h2>
          <div className="custom-grid">
            {project.detected_components
              .filter((comp) => comp.detected && comp.enabled)
              .map((comp) => {
                const key = comp.component
                const compPref = prefs.components[key]
                const materials = catalog.materials[key] || []
                const swatches = catalog.colors[key] || []
                const selectedMat =
                  materials.find((m) => m.id === compPref?.material_id) || materials[0]

                return (
                  <div key={key} className="custom-card">
                    <div className="custom-card__head">
                      <h3>{comp.label}</h3>
                      <span className="custom-card__area">
                        ~{comp.estimated_area_sqft.toLocaleString('en-IN')} sq.ft
                      </span>
                    </div>

                    <div className="field-group">
                      <label htmlFor={`mat-${key}`} className="field-label">
                        Material
                      </label>
                      <select
                        id={`mat-${key}`}
                        className="input"
                        value={compPref?.material_id || selectedMat?.id || ''}
                        onChange={(event) =>
                          updateComponentPref(key, { material_id: event.target.value })
                        }
                      >
                        {materials.map((mat) => (
                          <option key={mat.id} value={mat.id}>
                            {mat.name} — {formatInr(mat.material_rate_inr + mat.labor_rate_inr)}/sq.ft
                          </option>
                        ))}
                      </select>

                      {selectedMat ? (
                        <div className="mat-spec-box">
                          <p>
                            <strong>{selectedMat.category}</strong> · {selectedMat.texture}
                          </p>
                          <p>
                            <strong>Best for:</strong> {selectedMat.suitable_areas}
                          </p>
                          <p>
                            <strong>Coverage:</strong> {selectedMat.coverage_description} ·{' '}
                            <strong>Rates:</strong> Mat {formatInr(selectedMat.material_rate_inr)} + Labor{' '}
                            {formatInr(selectedMat.labor_rate_inr)} /sq.ft
                          </p>
                          <p>
                            <strong>Durability:</strong> {selectedMat.durability} ·{' '}
                            <strong>Care:</strong> {selectedMat.maintenance}
                          </p>
                        </div>
                      ) : null}
                    </div>

                    <div className="field-row">
                      <div className="field-group">
                        <label htmlFor={`finish-${key}`} className="field-label">
                          Finish
                        </label>
                        <select
                          id={`finish-${key}`}
                          className="input"
                          value={compPref?.finish || 'matte'}
                          onChange={(event) =>
                            updateComponentPref(key, { finish: event.target.value })
                          }
                        >
                          <option value="matte">Matte</option>
                          <option value="satin">Satin</option>
                          <option value="textured">Textured</option>
                          <option value="smooth">Smooth</option>
                          <option value="gloss">Gloss</option>
                          <option value="anodized">Anodized</option>
                          <option value="split-face">Split-Face</option>
                          <option value="honed">Honed</option>
                        </select>
                      </div>

                      <div className="field-group">
                        <label htmlFor={`color-${key}`} className="field-label">
                          Color ({compPref?.color_hex?.toUpperCase()})
                        </label>
                        <div className="color-controls">
                          <input
                            id={`color-${key}`}
                            type="color"
                            value={compPref?.color_hex || '#F1EFEA'}
                            onChange={(event) =>
                              updateComponentPref(key, { color_hex: event.target.value })
                            }
                            className="color-picker"
                          />
                          <div className="swatch-row">
                            {swatches.map((swatch) => (
                              <button
                                key={swatch.hex}
                                type="button"
                                title={swatch.name}
                                aria-label={`${comp.label} color ${swatch.name}`}
                                className={`swatch-btn${
                                  compPref?.color_hex?.toUpperCase() === swatch.hex.toUpperCase()
                                    ? ' is-selected'
                                    : ''
                                }`}
                                style={{ backgroundColor: swatch.hex }}
                                onClick={() =>
                                  updateComponentPref(key, { color_hex: swatch.hex })
                                }
                              />
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
          </div>
        </div>

        <div className="section-block engine-options">
          <h2 className="section-heading">4. AI Rendering Engine &amp; Design Notes</h2>
          <div className="engine-grid">
            <div className="field-group">
              <label htmlFor="gen-mode" className="field-label">
                Generation Mode
              </label>
              <select
                id="gen-mode"
                className="input"
                value={prefs.generation_mode}
                onChange={(event) =>
                  setPrefs({ ...prefs, generation_mode: event.target.value })
                }
              >
                <option value="auto">Auto (Cloudflare Workers AI + Local CV Fallback)</option>
                <option value="gemini">Cloudflare Workers AI (flux-2-klein-4b)</option>
                <option value="local">Local Architectural CV Engine (No API Call)</option>
              </select>
            </div>

            <div className="field-group">
              <label htmlFor="ai-strength" className="field-label">
                Transformation Intensity ({Math.round(prefs.ai_strength * 100)}%)
              </label>
              <input
                id="ai-strength"
                type="range"
                min="0.25"
                max="0.90"
                step="0.05"
                value={prefs.ai_strength}
                onChange={(event) =>
                  setPrefs({ ...prefs, ai_strength: Number(event.target.value) })
                }
              />
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="design-notes" className="field-label">
              Optional Renovation Notes
            </label>
            <input
              id="design-notes"
              type="text"
              className="input"
              placeholder="e.g. Add warm entrance portico lighting and modern glass balcony balustrade"
              value={prefs.notes || ''}
              onChange={(event) => setPrefs({ ...prefs, notes: event.target.value })}
            />
          </div>
        </div>

        <div className="step-footer">
          <button type="button" className="btn btn--outline" disabled={busy} onClick={onBack}>
            ← Back to Analysis
          </button>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy}
            onClick={() => onSaveAndGenerate(prefs)}
          >
            {busy ? 'Generating Renovation...' : 'Generate Renovated Design →'}
          </button>
        </div>
      </div>
    </section>
  )
}

/* ---------- Step 4: AI Visualization & Design Variants ---------- */

export function VisualizationStep({
  project,
  catalog,
  busy,
  onBack,
  onRegenerate,
  onSelectVariant,
  onNext,
}) {
  const originalUrl = resolveMediaUrl(project.original_image_url)
  const renovatedUrl = resolveMediaUrl(project.renovated_image_url)
  const cacheBustUrl = renovatedUrl
    ? `${renovatedUrl}?t=${encodeURIComponent(project.updated_at)}`
    : ''

  const [altStyleId, setAltStyleId] = useState(
    () =>
      catalog?.styles?.find((s) => s.id !== project.preferences?.style_id)?.id ||
      'contemporary_tropical',
  )

  return (
    <section className="wizard-stage" aria-labelledby="step4-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 4 · AI Image-to-Image Renovation</p>
        <h1 id="step4-title" className="wizard-intro__title">
          Renovated Exterior Visualization
        </h1>
        <p className="wizard-intro__subtitle">
          Compare generated design combinations while keeping your original house footprint,
          roofline, and openings intact.
        </p>
      </div>

      <div className="panel-card">
        <div className="panel-toolbar">
          <span
            className={`engine-badge${
              project.is_ai_image_generated ? ' is-ai' : ' is-warning'
            }`}
          >
            {project.is_ai_image_generated
              ? 'Genuine AI Image-to-Image (Cloudflare Flux)'
              : 'Procedural OpenCV Preview (Non-AI)'}
          </span>
          <div className="toolbar-actions">
            <button
              type="button"
              className="btn btn--outline btn--sm"
              disabled={busy}
              onClick={() => onRegenerate({ generation_mode: 'auto' })}
            >
              Try AI + Fallback
            </button>
            <button
              type="button"
              className="btn btn--ghost btn--sm"
              disabled={busy}
              onClick={() => onRegenerate({ generation_mode: 'local' })}
            >
              Procedural Preview
            </button>
          </div>
        </div>

        {!project.is_ai_image_generated && project.ai_limitation_reason ? (
          <div className="alert alert--warning" role="alert">
            <div className="alert__text">
              <strong>AI Image Editing Limitation:</strong> {project.ai_limitation_reason}
            </div>
          </div>
        ) : project.generation_note ? (
          <div className="alert alert--info" role="status">
            <p className="alert__text">{project.generation_note}</p>
          </div>
        ) : null}

        {project.architectural_plan ? (
          <div className="arch-plan-box">
            <h3>AI Architectural Redesign Plan (Gemini Vision Analysis of Your House)</h3>
            <pre className="arch-plan-box__text">{project.architectural_plan}</pre>
          </div>
        ) : null}

        <div className="compare-grid">
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Original Exterior</figcaption>
            <img src={originalUrl} alt="Original house" className="compare-card__img" />
          </figure>
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Renovated Visualization</figcaption>
            {cacheBustUrl ? (
              <img src={cacheBustUrl} alt="Renovated house" className="compare-card__img" />
            ) : (
              <div className="empty-preview">No visualization generated yet.</div>
            )}
          </figure>
        </div>

        {catalog?.styles?.length ? (
          <div className="variant-creator">
            <div className="variant-creator__info">
              <strong>Try Another Design Combination</strong>
              <span>Generate an alternate architectural style option to compare side-by-side.</span>
            </div>
            <div className="variant-creator__controls">
              <select
                aria-label="Alternate architectural style"
                className="input input--sm"
                value={altStyleId}
                onChange={(event) => setAltStyleId(event.target.value)}
              >
                {catalog.styles.map((style) => (
                  <option key={style.id} value={style.id}>
                    {style.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn--outline btn--sm"
                disabled={busy}
                onClick={() =>
                  onRegenerate({
                    style_id: altStyleId,
                    generation_mode: project.preferences?.generation_mode || 'auto',
                  })
                }
              >
                + Generate Option
              </button>
            </div>
          </div>
        ) : null}

        {project.design_variants?.length > 0 ? (
          <div className="variants-strip" aria-label="Generated design variants">
            {project.design_variants.map((variant, idx) => {
              const active = variant.variant_id === project.active_variant_id
              return (
                <button
                  key={variant.variant_id}
                  type="button"
                  disabled={busy}
                  className={`variant-chip${active ? ' is-active' : ''}`}
                  onClick={() => onSelectVariant(variant.variant_id)}
                >
                  <img
                    src={resolveMediaUrl(variant.image_url)}
                    alt={variant.label}
                    className="variant-chip__thumb"
                  />
                  <div className="variant-chip__meta">
                    <span className="variant-chip__title">
                      Option {idx + 1}: {variant.label}
                    </span>
                    <span className="variant-chip__engine">
                      {variant.is_ai_image_generated ? 'Cloudflare AI' : 'Procedural Preview'}
                    </span>
                  </div>
                </button>
              )
            })}
          </div>
        ) : null}

        {project.generation_prompt ? (
          <details className="prompt-details">
            <summary>View AI Renovation Specification Prompt</summary>
            <p>{project.generation_prompt}</p>
          </details>
        ) : null}

        <div className="step-footer">
          <button type="button" className="btn btn--outline" disabled={busy} onClick={onBack}>
            ← Adjust Style &amp; Colors
          </button>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy || !project.renovated_image_url}
            onClick={onNext}
          >
            Compare Before &amp; After →
          </button>
        </div>
      </div>
    </section>
  )
}

/* ---------- Step 5: Review & Adjust ---------- */

export function ReviewStep({
  project,
  busy,
  onSelectVariant,
  onAdjustPreferences,
  onRecalculateEstimate,
  onNext,
}) {
  const beforeSrc = resolveMediaUrl(project.original_image_url)
  const afterSrc = `${resolveMediaUrl(project.renovated_image_url)}?t=${encodeURIComponent(project.updated_at)}`
  const [widthDraft, setWidthDraft] = useState(String(project.reference_width_ft || 35))

  return (
    <section className="wizard-stage" aria-labelledby="step5-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 5 · Review &amp; Fine-Tune</p>
        <h1 id="step5-title" className="wizard-intro__title">
          Before &amp; After Inspection
        </h1>
        <p className="wizard-intro__subtitle">
          Drag the slider to verify preservation of house geometry, rooflines, and openings
          across your saved design combinations.
        </p>
      </div>

      <div className="panel-card">
        {project.design_variants?.length > 1 ? (
          <div className="variants-pills">
            {project.design_variants.map((variant, idx) => (
              <button
                key={variant.variant_id}
                type="button"
                disabled={busy}
                className={`btn btn--sm ${
                  variant.variant_id === project.active_variant_id
                    ? 'btn--primary'
                    : 'btn--outline'
                }`}
                onClick={() => onSelectVariant(variant.variant_id)}
              >
                Option {idx + 1}: {variant.label}
              </button>
            ))}
          </div>
        ) : null}

        <BeforeAfterSlider
          beforeSrc={beforeSrc}
          afterSrc={afterSrc}
          beforeAlt="Original house exterior"
          afterAlt="Renovated house exterior"
        />

        <div className="calibration-bar">
          <div className="calibration-bar__field">
            <label htmlFor="review-width" className="field-label">
              Confirm Facade Width for Measurements (ft)
            </label>
            <div className="calibration-bar__controls">
              <input
                id="review-width"
                type="number"
                min="10"
                max="200"
                value={widthDraft}
                onChange={(event) => setWidthDraft(event.target.value)}
                className="input input--sm"
              />
              <button
                type="button"
                className="btn btn--outline btn--sm"
                disabled={busy}
                onClick={() =>
                  onRecalculateEstimate({
                    reference_width_ft: Number(widthDraft) || 35,
                  })
                }
              >
                Apply Calibration
              </button>
            </div>
          </div>

          <button
            type="button"
            className="btn btn--outline btn--sm"
            onClick={onAdjustPreferences}
          >
            Edit Materials / Colors
          </button>
        </div>

        <div className="step-footer">
          <button
            type="button"
            className="btn btn--outline"
            disabled={busy}
            onClick={onAdjustPreferences}
          >
            ← Modify Design
          </button>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy}
            onClick={onNext}
          >
            View Areas &amp; Material Quantities →
          </button>
        </div>
      </div>
    </section>
  )
}

/* ---------- Step 6: Area & Material Quantities ---------- */

export function QuantitiesStep({
  project,
  busy,
  onBack,
  onRecalculate,
  onNext,
}) {
  const estimates = project.estimates
  const [areaInputs, setAreaInputs] = useState(() => {
    const init = {}
    if (estimates?.items) {
      for (const item of estimates.items) {
        init[item.component] = String(item.area_sqft)
      }
    }
    return init
  })

  const handleApplyOverrides = () => {
    const overrides = {}
    for (const [key, val] of Object.entries(areaInputs)) {
      const parsed = Number(val)
      if (!Number.isNaN(parsed) && parsed >= 0) {
        overrides[key] = parsed
      }
    }
    onRecalculate({ area_overrides: overrides })
  }

  return (
    <section className="wizard-stage" aria-labelledby="step6-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 6 · Surface Area &amp; Quantities</p>
        <h1 id="step6-title" className="wizard-intro__title">
          Approximate Surface Areas &amp; Material Quantities
        </h1>
        <p className="wizard-intro__subtitle">
          Values marked <strong>Approx.</strong> are estimated from 2D photo segmentation calibrated to{' '}
          {project.reference_width_ft} ft facade width. Override any area below with exact site measurements.
        </p>
      </div>

      <div className="panel-card">
        {estimates?.items?.length ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Component &amp; Basis</th>
                  <th>Selected Material</th>
                  <th>Area (sq.ft)</th>
                  <th>Wastage</th>
                  <th>Required Quantity</th>
                </tr>
              </thead>
              <tbody>
                {estimates.items.map((item) => (
                  <tr key={item.component}>
                    <td>
                      <div className="td-strong">{item.label}</div>
                      <div className="field-hint">
                        <span className={`tag-pill ${item.is_approximate ? 'is-approx' : 'is-manual'}`}>
                          {item.is_approximate ? 'Approx.' : 'Manual'}
                        </span>{' '}
                        {item.measurement_note}
                      </div>
                    </td>
                    <td>
                      <div className="mat-cell">
                        <span
                          className="comp-swatch"
                          style={{ backgroundColor: item.color_hex }}
                        />
                        <span>{item.material_name}</span>
                      </div>
                    </td>
                    <td>
                      <input
                        type="number"
                        min="0"
                        step="1"
                        aria-label={`${item.label} surface area in square feet`}
                        className="input input--sm input--num"
                        value={areaInputs[item.component] ?? item.area_sqft}
                        onChange={(event) =>
                          setAreaInputs({
                            ...areaInputs,
                            [item.component]: event.target.value,
                          })
                        }
                      />
                    </td>
                    <td>+{item.wastage_pct}%</td>
                    <td>
                      <div className="td-strong">
                        {item.quantity.toLocaleString('en-IN')} {item.unit}
                      </div>
                      {item.tile_count ? (
                        <div className="field-hint">
                          ~{item.tile_count.toLocaleString('en-IN')} pcs ({item.tile_size_label})
                        </div>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td colSpan={2} className="td-strong">
                    Total Exterior Surface Area
                  </td>
                  <td className="td-strong">
                    {estimates.total_area_sqft.toLocaleString('en-IN')} sq.ft
                  </td>
                  <td colSpan={2} />
                </tr>
              </tfoot>
            </table>
          </div>
        ) : (
          <p className="empty-preview">No enabled components to estimate.</p>
        )}

        <div className="step-footer">
          <div className="toolbar-actions">
            <button type="button" className="btn btn--outline" disabled={busy} onClick={onBack}>
              ← Back to Review
            </button>
            <button
              type="button"
              className="btn btn--outline"
              disabled={busy}
              onClick={handleApplyOverrides}
            >
              Recalculate Quantities
            </button>
          </div>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy}
            onClick={onNext}
          >
            View &amp; Edit Cost Estimate (₹) →
          </button>
        </div>
      </div>
    </section>
  )
}

/* ---------- Step 7: Cost Estimation (INR with Live Editable Rates) ---------- */

export function CostEstimateStep({ project, busy, onSaveRates, onBack, onNext }) {
  const estimates = project.estimates
  const [rateDrafts, setRateDrafts] = useState(() => {
    const init = {}
    if (estimates?.items) {
      for (const item of estimates.items) {
        init[item.component] = {
          material_rate_inr: String(item.material_rate_inr),
          labor_rate_inr: String(item.labor_rate_inr),
        }
      }
    }
    return init
  })

  // Recompute costs instantaneously on the client as the user edits any rate
  const liveItems = (estimates?.items || []).map((item) => {
    const draft = rateDrafts[item.component]
    const matRate =
      draft && draft.material_rate_inr !== '' && !Number.isNaN(Number(draft.material_rate_inr))
        ? Math.max(0, Number(draft.material_rate_inr))
        : item.material_rate_inr
    const labRate =
      draft && draft.labor_rate_inr !== '' && !Number.isNaN(Number(draft.labor_rate_inr))
        ? Math.max(0, Number(draft.labor_rate_inr))
        : item.labor_rate_inr
    const effectiveArea = item.area_sqft * (1 + item.wastage_pct / 100)
    const matCost = Math.round(effectiveArea * matRate * 100) / 100
    const labCost = Math.round(item.area_sqft * labRate * 100) / 100
    return {
      ...item,
      material_rate_inr: matRate,
      labor_rate_inr: labRate,
      material_cost_inr: matCost,
      labor_cost_inr: labCost,
      total_cost_inr: Math.round((matCost + labCost) * 100) / 100,
    }
  })

  const matSubtotal = liveItems.reduce((sum, i) => sum + i.material_cost_inr, 0)
  const labSubtotal = liveItems.reduce((sum, i) => sum + i.labor_cost_inr, 0)
  const directTotal = matSubtotal + labSubtotal
  const scaffoldingPrep = Math.round(directTotal * 0.05 * 100) / 100
  const gstAmount = Math.round((directTotal + scaffoldingPrep) * 0.18 * 100) / 100
  const grandTotal = Math.round((directTotal + scaffoldingPrep + gstAmount) * 100) / 100

  const hasUnsavedRates = liveItems.some((liveItem, idx) => {
    const orig = estimates?.items?.[idx]
    return (
      orig &&
      (liveItem.material_rate_inr !== orig.material_rate_inr ||
        liveItem.labor_rate_inr !== orig.labor_rate_inr)
    )
  })

  const buildRateOverridesPayload = () => {
    const overrides = {}
    for (const item of liveItems) {
      overrides[item.component] = {
        material_rate_inr: item.material_rate_inr,
        labor_rate_inr: item.labor_rate_inr,
      }
    }
    return overrides
  }

  return (
    <section className="wizard-stage" aria-labelledby="step7-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 7 · Component-Wise Budget</p>
        <h1 id="step7-title" className="wizard-intro__title">
          Renovation Cost Estimation (INR)
        </h1>
        <p className="wizard-intro__subtitle">
          Separate material and labour costs in Indian Rupees (₹), including wastage, 5%
          preparation/scaffolding, and 18% GST. Edit any rate below for instant recalculation.
        </p>
      </div>

      <div className="panel-card">
        {estimates ? (
          <>
            <div className="summary-cards">
              <div className="summary-card">
                <span className="summary-card__label">Materials (incl. wastage)</span>
                <strong className="summary-card__value">{formatInr(matSubtotal)}</strong>
              </div>
              <div className="summary-card">
                <span className="summary-card__label">Labour &amp; Installation</span>
                <strong className="summary-card__value">{formatInr(labSubtotal)}</strong>
              </div>
              <div className="summary-card">
                <span className="summary-card__label">Prep &amp; Scaffolding (5%)</span>
                <strong className="summary-card__value">{formatInr(scaffoldingPrep)}</strong>
              </div>
              <div className="summary-card">
                <span className="summary-card__label">GST (18%)</span>
                <strong className="summary-card__value">{formatInr(gstAmount)}</strong>
              </div>
              <div className="summary-card summary-card--highlight">
                <span className="summary-card__label">Estimated Grand Total</span>
                <strong className="summary-card__value">{formatInr(grandTotal)}</strong>
              </div>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Component</th>
                    <th>Area</th>
                    <th>Mat Rate (₹/sq.ft)</th>
                    <th>Labour Rate (₹/sq.ft)</th>
                    <th>Material Cost</th>
                    <th>Labour Cost</th>
                    <th>Total</th>
                    <th>Share</th>
                  </tr>
                </thead>
                <tbody>
                  {liveItems.map((item) => {
                    const sharePct =
                      grandTotal > 0 ? Math.round((item.total_cost_inr / grandTotal) * 100) : 0
                    const draft = rateDrafts[item.component] || {
                      material_rate_inr: String(item.material_rate_inr),
                      labor_rate_inr: String(item.labor_rate_inr),
                    }
                    return (
                      <tr key={item.component}>
                        <td className="td-strong">{item.label}</td>
                        <td>{item.area_sqft.toLocaleString('en-IN')} sq.ft</td>
                        <td>
                          <input
                            type="number"
                            min="0"
                            step="5"
                            aria-label={`${item.label} material rate in INR`}
                            className="input input--sm input--rate"
                            value={draft.material_rate_inr}
                            onChange={(event) =>
                              setRateDrafts({
                                ...rateDrafts,
                                [item.component]: {
                                  ...draft,
                                  material_rate_inr: event.target.value,
                                },
                              })
                            }
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            min="0"
                            step="5"
                            aria-label={`${item.label} labor rate in INR`}
                            className="input input--sm input--rate"
                            value={draft.labor_rate_inr}
                            onChange={(event) =>
                              setRateDrafts({
                                ...rateDrafts,
                                [item.component]: {
                                  ...draft,
                                  labor_rate_inr: event.target.value,
                                },
                              })
                            }
                          />
                        </td>
                        <td>{formatInr(item.material_cost_inr)}</td>
                        <td>{formatInr(item.labor_cost_inr)}</td>
                        <td className="td-strong">{formatInr(item.total_cost_inr)}</td>
                        <td>
                          <div className="share-bar">
                            <div
                              className="share-bar__fill"
                              style={{ width: `${Math.max(4, sharePct)}%` }}
                            />
                            <span>{sharePct}%</span>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="empty-preview">No estimate data available.</p>
        )}

        <div className="step-footer">
          <div className="toolbar-actions">
            <button type="button" className="btn btn--outline" onClick={onBack}>
              ← Back to Quantities
            </button>
            {hasUnsavedRates ? (
              <button
                type="button"
                className="btn btn--outline"
                disabled={busy}
                onClick={() => onSaveRates(buildRateOverridesPayload())}
              >
                Save Edited Rates
              </button>
            ) : null}
          </div>
          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={busy}
            onClick={async () => {
              if (hasUnsavedRates) {
                await onSaveRates(buildRateOverridesPayload())
              }
              onNext()
            }}
          >
            Proceed to PDF Report →
          </button>
        </div>
      </div>
    </section>
  )
}

/* ---------- Step 8: Downloadable PDF Report ---------- */

export function ReportStep({ project, catalog, onBack, onStartNew }) {
  const [downloading, setDownloading] = useState(false)
  const [downloadError, setDownloadError] = useState('')

  const originalUrl = resolveMediaUrl(project.original_image_url)
  const renovatedUrl = `${resolveMediaUrl(project.renovated_image_url)}?t=${encodeURIComponent(project.updated_at)}`
  const styleObj = catalog?.styles?.find((s) => s.id === project.preferences?.style_id)

  const handleDownloadPdf = async () => {
    setDownloading(true)
    setDownloadError('')
    try {
      const url = getReportDownloadUrl(project.id)
      const response = await fetch(url)
      if (!response.ok) {
        throw new Error(`Failed to generate PDF report (${response.status})`)
      }
      const blob = await response.blob()
      const objectUrl = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = `${project.name.replace(/[^a-z0-9_-]+/gi, '_')}_report.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(objectUrl)
    } catch (err) {
      setDownloadError(err.message || 'Could not download PDF report.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <section className="wizard-stage" aria-labelledby="step8-title">
      <div className="wizard-intro">
        <p className="wizard-intro__eyebrow">Step 8 · Complete Renovation Report</p>
        <h1 id="step8-title" className="wizard-intro__title">
          Download Your Renovation Report
        </h1>
        <p className="wizard-intro__subtitle">
          Your architectural renovation package includes before-and-after visuals,
          material specifications, approximate/manual areas, quantities, and itemized INR costs.
        </p>
      </div>

      <div className="panel-card">
        {downloadError ? (
          <div className="alert alert--error" role="alert">
            <p className="alert__text">{downloadError}</p>
          </div>
        ) : null}

        <div className="report-hero">
          <div>
            <h2 className="report-hero__title">{project.name}</h2>
            <p className="report-hero__meta">
              Style: <strong>{styleObj?.name || 'Custom Exterior'}</strong> · Scope:{' '}
              <strong>{(project.preferences?.renovation_scope || 'moderate').toUpperCase()}</strong> ·
              Total Area:{' '}
              <strong>{project.estimates?.total_area_sqft?.toLocaleString('en-IN') || 0} sq.ft</strong>{' '}
              · Grand Total:{' '}
              <strong>{formatInr(project.estimates?.grand_total_inr || 0)}</strong>
            </p>
          </div>

          <button
            type="button"
            className="btn btn--primary btn--lg"
            disabled={downloading}
            onClick={handleDownloadPdf}
          >
            {downloading ? 'Preparing PDF...' : 'Download PDF Report'}
          </button>
        </div>

        <div className="compare-grid">
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Original House</figcaption>
            <img src={originalUrl} alt="Original house" className="compare-card__img" />
          </figure>
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Renovated House</figcaption>
            <img src={renovatedUrl} alt="Renovated house" className="compare-card__img" />
          </figure>
        </div>

        <div className="step-footer">
          <button type="button" className="btn btn--outline" onClick={onBack}>
            ← Back to Cost Estimate
          </button>
          <button type="button" className="btn btn--outline" onClick={onStartNew}>
            Start Another Renovation
          </button>
        </div>
      </div>
    </section>
  )
}
