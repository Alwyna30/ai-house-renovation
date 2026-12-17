import { useCallback, useEffect, useRef, useState } from 'react'
import aiPreviewImg from './assets/AI-Image.png'
import {
  analyzeProject,
  createProjectFromUpload,
  deleteProject,
  estimateCosts,
  fetchCatalog,
  generateRenovation,
  getProject,
  listProjects,
  saveComponentMask,
  savePreferences,
  updateProject,
} from './api'
import ProjectsDrawer from './components/ProjectsDrawer'
import {
  AnalysisStep,
  CostEstimateStep,
  PreferencesStep,
  QuantitiesStep,
  ReportStep,
  ReviewStep,
  VisualizationStep,
} from './components/StepComponents'

/* ---------- Constants ---------- */

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024 // 10 MB
const ALLOWED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const ALLOWED_EXTENSIONS = /\.(jpe?g|png|webp)$/i

const WIZARD_STEPS = [
  { number: 1, label: 'Upload Photo' },
  { number: 2, label: 'AI Analysis' },
  { number: 3, label: 'Style & Materials' },
  { number: 4, label: 'Visualization' },
  { number: 5, label: 'Review & Adjust' },
  { number: 6, label: 'Area & Quantities' },
  { number: 7, label: 'Cost Estimate' },
  { number: 8, label: 'Renovation Report' },
]

const PHOTO_TIPS = [
  'Capture the full front facade and roofline',
  'Use clear, natural daylight without heavy shadows',
  'Avoid obstructions like cars or large trees in front',
]

/* ---------- Helpers ---------- */

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function getFileFormatLabel(file) {
  const mime = file.type?.toLowerCase()
  if (mime === 'image/jpeg') return 'JPG / JPEG'
  if (mime === 'image/png') return 'PNG'
  if (mime === 'image/webp') return 'WEBP'
  const match = file.name.match(/\.([^.]+)$/)
  return match ? match[1].toUpperCase() : 'IMAGE'
}

function validateImageFile(file) {
  if (!file) {
    return 'No file was selected.'
  }

  const mime = file.type ? file.type.toLowerCase() : ''
  const hasValidMime = mime ? ALLOWED_MIME_TYPES.has(mime) : false
  const hasValidExt = ALLOWED_EXTENSIONS.test(file.name)
  const isTypeValid = mime
    ? hasValidMime && (!file.name.includes('.') || hasValidExt)
    : hasValidExt

  if (!isTypeValid) {
    return 'Unsupported file format. Please upload a JPG, JPEG, PNG, or WEBP image.'
  }

  if (file.size === 0) {
    return 'The selected file is empty. Please choose a valid house photograph.'
  }

  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `File is too large (${formatFileSize(file.size)}). Maximum allowed file size is 10 MB.`
  }

  return null
}

/* ---------- Icons ---------- */

const ICON_PATHS = {
  logo: (
    <>
      <path d="M3 11 12 4l9 7" />
      <path d="M5 10v10h14V10" />
      <path d="M10 20v-6h4v6" />
    </>
  ),
  upload: (
    <>
      <path d="M12 16V5M7 10l5-5 5 5" />
      <path d="M5 19h14" />
    </>
  ),
  image: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <circle cx="9" cy="10" r="1.5" />
      <path d="m21 16-5-5-8 8" />
    </>
  ),
  replace: (
    <>
      <path d="M3 12a9 9 0 0 1 15.36-6.36L21 8" />
      <path d="M21 3v5h-5" />
      <path d="M21 12a9 9 0 0 1-15.36 6.36L3 16" />
      <path d="M3 21v-5h5" />
    </>
  ),
  trash: (
    <>
      <path d="M4 7h16" />
      <path d="M10 11v6M14 11v6" />
      <path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12" />
      <path d="M9 7V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3" />
    </>
  ),
  arrowRight: <path d="M5 12h14M13 6l6 6-6 6" />,
  check: <path d="M5 12.5 9.5 17 19 7.5" />,
  checkCircle: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8.5 12.2 2.3 2.3 4.7-4.8" />
    </>
  ),
  alert: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8v5M12 16h.01" />
    </>
  ),
  close: <path d="M6 6l12 12M18 6 6 18" />,
  folder: (
    <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
  ),
}

function Icon({ name, size = 20 }) {
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {ICON_PATHS[name]}
    </svg>
  )
}

/* ---------- Header & Progress ---------- */

function WizardHeader({ activeStep, projectName, projectCount, onOpenProjects }) {
  return (
    <header className="topbar">
      <div className="topbar__inner">
        <div className="brand">
          <span className="brand__mark">
            <Icon name="logo" size={22} />
          </span>
          <div className="brand__text">
            <span className="brand__name">AI House Renovation</span>
            {projectName ? (
              <span className="brand__project"> · {projectName}</span>
            ) : null}
          </div>
        </div>

        <div className="topbar__right">
          <button
            type="button"
            className="btn btn--outline btn--sm"
            onClick={onOpenProjects}
          >
            <Icon name="folder" size={16} />
            <span>My Projects ({projectCount})</span>
          </button>
          <span className="step-pill" aria-label="Current step">
            Step {activeStep} of {WIZARD_STEPS.length}
          </span>
        </div>
      </div>
    </header>
  )
}

function WizardProgress({ activeStep, maxStep, onSelectStep }) {
  return (
    <div className="wizard-progress" aria-label="Renovation wizard steps">
      <ol className="wizard-progress__list">
        {WIZARD_STEPS.map((step) => {
          const isActive = step.number === activeStep
          const isCompleted = step.number < activeStep
          const isClickable = step.number <= maxStep && step.number !== activeStep
          return (
            <li
              key={step.number}
              className={`wizard-progress__item${isActive ? ' is-active' : ''}${
                isCompleted ? ' is-done' : ''
              }${isClickable ? ' is-clickable' : ''}`}
              aria-current={isActive ? 'step' : undefined}
            >
              <button
                type="button"
                className="wizard-progress__btn"
                disabled={!isClickable}
                onClick={() => isClickable && onSelectStep(step.number)}
              >
                <span className="wizard-progress__num">{step.number}</span>
                <span className="wizard-progress__label">{step.label}</span>
              </button>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

/* ---------- Step 1: Upload Photo ---------- */

function PhotoUploadStep({ busy, onUploadAndAnalyze }) {
  const [selectedImage, setSelectedImage] = useState(null)
  const [isDragging, setIsDragging] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [projectName, setProjectName] = useState('')
  const [facadeWidthFt, setFacadeWidthFt] = useState('35')

  const fileInputRef = useRef(null)
  const dragDepthRef = useRef(0)

  useEffect(() => {
    const url = selectedImage?.previewUrl
    return () => {
      if (url) {
        URL.revokeObjectURL(url)
      }
    }
  }, [selectedImage?.previewUrl])

  const openFilePicker = () => {
    fileInputRef.current?.click()
  }

  const processFile = (file) => {
    const validationError = validateImageFile(file)
    if (validationError) {
      setErrorMessage(validationError)
      return
    }

    const previewUrl = URL.createObjectURL(file)
    setErrorMessage('')
    setSelectedImage({
      file,
      previewUrl,
      dimensions: null,
    })
    if (!projectName) {
      const baseName = file.name.replace(/\.[^.]+$/, '')
      setProjectName(`${baseName} Renovation`)
    }
  }

  const handleFileInputChange = (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (file) {
      processFile(file)
    }
  }

  const handleDragEnter = (event) => {
    event.preventDefault()
    event.stopPropagation()
    dragDepthRef.current += 1
    setIsDragging(true)
  }

  const handleDragOver = (event) => {
    event.preventDefault()
    event.stopPropagation()
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = 'copy'
    }
  }

  const handleDragLeave = (event) => {
    event.preventDefault()
    event.stopPropagation()
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
    if (dragDepthRef.current === 0) {
      setIsDragging(false)
    }
  }

  const handleDrop = (event) => {
    event.preventDefault()
    event.stopPropagation()
    dragDepthRef.current = 0
    setIsDragging(false)

    const files = event.dataTransfer?.files
    if (!files || files.length === 0) {
      return
    }

    processFile(files[0])
  }

  const handleImageLoad = (event) => {
    const { naturalWidth, naturalHeight } = event.currentTarget
    setSelectedImage((current) =>
      current
        ? {
            ...current,
            dimensions: { width: naturalWidth, height: naturalHeight },
          }
        : null,
    )
  }

  const handleImageError = () => {
    setSelectedImage(null)
    setErrorMessage(
      'Unable to preview this file. Please upload a valid JPG, JPEG, PNG, or WEBP image.',
    )
  }

  const handleRemove = () => {
    setSelectedImage(null)
    setErrorMessage('')
    setProjectName('')
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const handleContinue = () => {
    if (!selectedImage || busy) return
    onUploadAndAnalyze({
      file: selectedImage.file,
      projectName,
      referenceWidthFt: Number(facadeWidthFt) || 35,
    })
  }

  return (
    <section className="wizard-stage wizard-stage--step1" aria-labelledby="step-title">
      {!selectedImage ? (
        <>
          <div className="step1-grid">
            <div className="step1-left">
              <div className="wizard-intro wizard-intro--left">
                <p className="wizard-intro__eyebrow">Step 1 · Exterior Photo Upload</p>
                <h1 id="step-title" className="wizard-intro__title">
                  Upload Your House Exterior Photo
                </h1>
                <p className="wizard-intro__subtitle">
                  Begin your guided renovation journey with a clear photograph of your
                  home exterior. Our Computer Vision &amp; AI pipeline will segment
                  components, generate realistic redesigns, and calculate INR cost
                  estimates.
                </p>
              </div>

              <div
                className={`upload-card upload-card--drop${isDragging ? ' is-dragging' : ''}`}
                onDragEnter={handleDragEnter}
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  className="sr-only"
                  accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                  onChange={handleFileInputChange}
                  aria-label="Upload house exterior photograph"
                />

                {errorMessage ? (
                  <div className="alert alert--error" role="alert">
                    <span className="alert__icon">
                      <Icon name="alert" size={18} />
                    </span>
                    <p className="alert__text">{errorMessage}</p>
                    <button
                      type="button"
                      className="alert__close"
                      onClick={() => setErrorMessage('')}
                      aria-label="Dismiss error message"
                    >
                      <Icon name="close" size={16} />
                    </button>
                  </div>
                ) : null}

                <div
                  className={`dropzone${isDragging ? ' is-dragging' : ''}`}
                  onClick={openFilePicker}
                >
                  <span className="dropzone__icon">
                    <Icon name="upload" size={26} />
                  </span>
                  <h2 className="dropzone__title">
                    {isDragging
                      ? 'Drop your house photo here'
                      : 'Drag and drop your house photograph'}
                  </h2>
                  <p className="dropzone__hint">
                    or browse your device to select an exterior photo
                  </p>
                  <button
                    type="button"
                    className="btn btn--primary"
                    onClick={(event) => {
                      event.stopPropagation()
                      openFilePicker()
                    }}
                  >
                    <span>Choose Photo</span>
                  </button>
                  <p className="dropzone__specs">
                    Accepted formats: JPG, JPEG, PNG, WEBP · Maximum size: 10 MB
                  </p>
                </div>
              </div>
            </div>

            <div className="step1-right">
              <div className="showcase-card">
                <img
                  src={aiPreviewImg}
                  alt="Before and AI Redesign house renovation preview"
                  className="showcase-card__img"
                />
              </div>
            </div>
          </div>

          <div className="tips tips--bar" aria-label="Photography tips">
            <ul className="tips__list">
              {PHOTO_TIPS.map((tip) => (
                <li key={tip} className="tips__item">
                  <Icon name="checkCircle" size={17} />
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          </div>
        </>
      ) : (
        <>
          <div className="wizard-intro">
            <p className="wizard-intro__eyebrow">Step 1 · Exterior Photo Upload</p>
            <h1 id="step-title" className="wizard-intro__title">
              Upload Your House Exterior Photo
            </h1>
            <p className="wizard-intro__subtitle">
              Confirm your project name and approximate facade width before running
              Computer Vision segmentation.
            </p>
          </div>

          <div
            className={`upload-card${isDragging ? ' is-dragging' : ''}`}
            onDragEnter={handleDragEnter}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
          >
            <input
              ref={fileInputRef}
              type="file"
              className="sr-only"
              accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
              onChange={handleFileInputChange}
              aria-label="Upload house exterior photograph"
            />

            {errorMessage ? (
              <div className="alert alert--error" role="alert">
                <span className="alert__icon">
                  <Icon name="alert" size={18} />
                </span>
                <p className="alert__text">{errorMessage}</p>
                <button
                  type="button"
                  className="alert__close"
                  onClick={() => setErrorMessage('')}
                  aria-label="Dismiss error message"
                >
                  <Icon name="close" size={16} />
                </button>
              </div>
            ) : null}

            <div className="preview-panel">
              <div className="preview-frame">
                <img
                  src={selectedImage.previewUrl}
                  alt={`Preview of ${selectedImage.file.name}`}
                  className="preview-frame__image"
                  onLoad={handleImageLoad}
                  onError={handleImageError}
                />
                {isDragging ? (
                  <div className="preview-frame__overlay">
                    <Icon name="upload" size={28} />
                    <span>Drop to replace photograph</span>
                  </div>
                ) : null}
              </div>

              <div className="file-meta">
                <div className="file-meta__primary">
                  <span className="file-meta__badge">
                    {getFileFormatLabel(selectedImage.file)}
                  </span>
                  <span
                    className="file-meta__name"
                    title={selectedImage.file.name}
                  >
                    {selectedImage.file.name}
                  </span>
                </div>
                <div className="file-meta__details">
                  <span>{formatFileSize(selectedImage.file.size)}</span>
                  {selectedImage.dimensions ? (
                    <span>
                      {selectedImage.dimensions.width} ×{' '}
                      {selectedImage.dimensions.height} px
                    </span>
                  ) : null}
                </div>
              </div>

              <div className="setup-fields">
                <div className="field-group">
                  <label htmlFor="project-name-input" className="field-label">
                    Project Name
                  </label>
                  <input
                    id="project-name-input"
                    type="text"
                    className="input"
                    value={projectName}
                    onChange={(event) => setProjectName(event.target.value)}
                    placeholder="My House Exterior Renovation"
                  />
                </div>
                <div className="field-group">
                  <label htmlFor="facade-width-start" className="field-label">
                    Approx. Facade Width (ft)
                  </label>
                  <input
                    id="facade-width-start"
                    type="number"
                    min="10"
                    max="200"
                    className="input"
                    value={facadeWidthFt}
                    onChange={(event) => setFacadeWidthFt(event.target.value)}
                  />
                </div>
              </div>

              <div className="preview-actions">
                <div className="preview-actions__secondary">
                  <button
                    type="button"
                    className="btn btn--outline"
                    disabled={busy}
                    onClick={openFilePicker}
                  >
                    <Icon name="replace" size={17} />
                    <span>Replace Photo</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--ghost-danger"
                    disabled={busy}
                    onClick={handleRemove}
                  >
                    <Icon name="trash" size={17} />
                    <span>Remove</span>
                  </button>
                </div>

                <button
                  type="button"
                  className="btn btn--primary btn--lg"
                  disabled={busy}
                  onClick={handleContinue}
                >
                  <span>
                    {busy ? 'Uploading & Analyzing...' : 'Continue & Analyze'}
                  </span>
                  <Icon name="arrowRight" size={18} />
                </button>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  )
}

/* ---------- App ---------- */

function App() {
  const [activeStep, setActiveStep] = useState(1)
  const [project, setProject] = useState(null)
  const [projects, setProjects] = useState([])
  const [catalog, setCatalog] = useState(null)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [loadingProjects, setLoadingProjects] = useState(false)
  const [busy, setBusy] = useState(false)
  const [busyMessage, setBusyMessage] = useState('')
  const [globalError, setGlobalError] = useState('')

  const refreshProjectsList = useCallback(async () => {
    setLoadingProjects(true)
    try {
      const items = await listProjects()
      setProjects(items)
    } catch {
      // Backend might still be starting up; individual actions surface errors clearly
    } finally {
      setLoadingProjects(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    fetchCatalog()
      .then((data) => {
        if (active) setCatalog(data)
      })
      .catch(() => {})
    listProjects()
      .then((items) => {
        if (active) setProjects(items)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [])

  const maxReachedStep = project
    ? Math.max(
        project.current_step || 1,
        project.renovated_image_url ? 8 : project.detected_components?.length ? 3 : 1,
      )
    : 1

  const runAction = async (label, fn) => {
    setBusy(true)
    setBusyMessage(label)
    setGlobalError('')
    try {
      return await fn()
    } catch (error) {
      setGlobalError(error.message || 'An unexpected error occurred.')
      return null
    } finally {
      setBusy(false)
      setBusyMessage('')
    }
  }

  const handleUploadAndAnalyze = async ({ file, projectName, referenceWidthFt }) => {
    await runAction(
      'Uploading photo and running Computer Vision architectural segmentation...',
      async () => {
        const created = await createProjectFromUpload({
          file,
          projectName,
          referenceWidthFt,
        })
        const analyzed = await analyzeProject(created.id)
        setProject(analyzed)
        setActiveStep(2)
        await refreshProjectsList()
      },
    )
  }

  const handleOpenProject = async (projectId) => {
    setDrawerOpen(false)
    await runAction('Loading renovation project...', async () => {
      const loaded = await getProject(projectId)
      setProject(loaded)
      setActiveStep(Math.max(1, Math.min(8, loaded.current_step || 2)))
    })
  }

  const handleRenameProject = async (projectId, newName) => {
    await runAction('Renaming project...', async () => {
      const updated = await updateProject(projectId, { name: newName })
      if (project?.id === projectId) {
        setProject(updated)
      }
      await refreshProjectsList()
    })
  }

  const handleDeleteProject = async (projectId) => {
    await runAction('Deleting project...', async () => {
      await deleteProject(projectId)
      if (project?.id === projectId) {
        setProject(null)
        setActiveStep(1)
      }
      await refreshProjectsList()
    })
  }

  const handleStartNew = () => {
    setDrawerOpen(false)
    setProject(null)
    setActiveStep(1)
    setGlobalError('')
  }

  const handleUpdateCalibration = async (widthFt) => {
    if (!project) return
    await runAction('Recalibrating surface areas...', async () => {
      const updated = await updateProject(project.id, {
        reference_width_ft: widthFt,
      })
      setProject(updated)
      await refreshProjectsList()
    })
  }

  const handleReanalyze = async () => {
    if (!project) return
    await runAction('Re-running architectural segmentation...', async () => {
      const analyzed = await analyzeProject(project.id)
      setProject(analyzed)
      await refreshProjectsList()
    })
  }

  const handleToggleComponent = async (compKey, enabled) => {
    if (!project) return
    await runAction('Updating component selection...', async () => {
      const updated = await updateProject(project.id, {
        enabled_components: { [compKey]: enabled },
      })
      setProject(updated)
    })
  }

  const handleSaveMask = async (component, maskPngBase64) => {
    if (!project) return
    await runAction('Saving corrected region mask and updating overlay...', async () => {
      const updated = await saveComponentMask(project.id, {
        component,
        maskPngBase64,
        enabled: true,
      })
      setProject(updated)
      await refreshProjectsList()
    })
  }

  const handleSaveAndGenerate = async (preferences) => {
    if (!project) return
    await runAction(
      'Saving preferences and generating renovated exterior visualization...',
      async () => {
        await savePreferences(project.id, preferences)
        const generated = await generateRenovation(project.id, {
          generation_mode: preferences.generation_mode,
          renovation_scope: preferences.renovation_scope,
          ai_strength: preferences.ai_strength,
        })
        setProject(generated)
        setActiveStep(4)
        await refreshProjectsList()
      },
    )
  }

  const handleRegenerate = async (payload) => {
    if (!project) return
    await runAction('Generating renovated design option...', async () => {
      const generated = await generateRenovation(project.id, payload)
      setProject(generated)
      await refreshProjectsList()
    })
  }

  const handleSelectVariant = async (variantId) => {
    if (!project) return
    await runAction('Switching active renovation variant...', async () => {
      const updated = await updateProject(project.id, {
        active_variant_id: variantId,
      })
      setProject(updated)
      await refreshProjectsList()
    })
  }

  const handleRecalculateEstimate = async (payload) => {
    if (!project) return
    await runAction('Calculating surface areas and INR costs...', async () => {
      const updated = await estimateCosts(project.id, payload)
      setProject(updated)
      await refreshProjectsList()
    })
  }

  const goToStep = async (nextStep) => {
    setActiveStep(nextStep)
    if (project && nextStep > project.current_step) {
      try {
        const updated = await updateProject(project.id, { current_step: nextStep })
        setProject(updated)
        await refreshProjectsList()
      } catch {
        // Non-blocking step sync
      }
    }
  }

  return (
    <div className="app">
      <WizardHeader
        activeStep={activeStep}
        projectName={project?.name}
        projectCount={projects.length}
        onOpenProjects={() => {
          refreshProjectsList()
          setDrawerOpen(true)
        }}
      />

      <main className="main">
        <div className="wizard-container">
          <WizardProgress
            activeStep={activeStep}
            maxStep={maxReachedStep}
            onSelectStep={goToStep}
          />

          {globalError ? (
            <div className="alert alert--error" role="alert">
              <span className="alert__icon">
                <Icon name="alert" size={18} />
              </span>
              <p className="alert__text">{globalError}</p>
              <button
                type="button"
                className="alert__close"
                onClick={() => setGlobalError('')}
                aria-label="Dismiss error"
              >
                <Icon name="close" size={16} />
              </button>
            </div>
          ) : null}

          {busy && busyMessage ? (
            <div className="busy-banner" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>{busyMessage}</span>
            </div>
          ) : null}

          {activeStep === 1 || !project ? (
            <PhotoUploadStep
              busy={busy}
              onUploadAndAnalyze={handleUploadAndAnalyze}
            />
          ) : null}

          {activeStep === 2 && project ? (
            <AnalysisStep
              key={`${project.id}-${project.updated_at}`}
              project={project}
              busy={busy}
              onUpdateCalibration={handleUpdateCalibration}
              onReanalyze={handleReanalyze}
              onToggleComponent={handleToggleComponent}
              onSaveMask={handleSaveMask}
              onNext={() => goToStep(3)}
            />
          ) : null}

          {activeStep === 3 && project ? (
            <PreferencesStep
              key={`${project.id}-${project.updated_at}`}
              project={project}
              catalog={catalog}
              busy={busy}
              onBack={() => goToStep(2)}
              onSaveAndGenerate={handleSaveAndGenerate}
            />
          ) : null}

          {activeStep === 4 && project ? (
            <VisualizationStep
              project={project}
              catalog={catalog}
              busy={busy}
              onBack={() => goToStep(3)}
              onRegenerate={handleRegenerate}
              onSelectVariant={handleSelectVariant}
              onNext={() => goToStep(5)}
            />
          ) : null}

          {activeStep === 5 && project ? (
            <ReviewStep
              key={`${project.id}-${project.updated_at}`}
              project={project}
              busy={busy}
              onSelectVariant={handleSelectVariant}
              onAdjustPreferences={() => goToStep(3)}
              onRecalculateEstimate={handleRecalculateEstimate}
              onNext={async () => {
                await handleRecalculateEstimate({})
                goToStep(6)
              }}
            />
          ) : null}

          {activeStep === 6 && project ? (
            <QuantitiesStep
              key={`${project.id}-${project.updated_at}`}
              project={project}
              busy={busy}
              onBack={() => goToStep(5)}
              onRecalculate={handleRecalculateEstimate}
              onNext={() => goToStep(7)}
            />
          ) : null}

          {activeStep === 7 && project ? (
            <CostEstimateStep
              key={`${project.id}-${project.updated_at}`}
              project={project}
              busy={busy}
              onSaveRates={(rateOverrides) =>
                handleRecalculateEstimate({ rate_overrides: rateOverrides })
              }
              onBack={() => goToStep(6)}
              onNext={() => goToStep(8)}
            />
          ) : null}

          {activeStep === 8 && project ? (
            <ReportStep
              project={project}
              catalog={catalog}
              onBack={() => goToStep(7)}
              onStartNew={handleStartNew}
            />
          ) : null}
        </div>
      </main>

      <ProjectsDrawer
        open={drawerOpen}
        projects={projects}
        activeProjectId={project?.id}
        loading={loadingProjects}
        onClose={() => setDrawerOpen(false)}
        onSelectProject={handleOpenProject}
        onRenameProject={handleRenameProject}
        onDeleteProject={handleDeleteProject}
        onStartNew={handleStartNew}
      />
    </div>
  )
}

export default App
