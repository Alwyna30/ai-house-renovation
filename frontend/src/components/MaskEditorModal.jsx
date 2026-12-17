import { useEffect, useRef, useState } from 'react'
import { resolveMediaUrl } from '../api'

export default function MaskEditorModal({
  component,
  originalImageUrl,
  dimensions,
  busy,
  onClose,
  onSaveMask,
}) {
  const [tool, setTool] = useState('add') // 'add' | 'erase' | 'box'
  const [brushSize, setBrushSize] = useState(24)
  const canvasRef = useRef(null)
  const drawingRef = useRef(false)
  const boxStartRef = useRef(null)
  const snapshotRef = useRef(null)

  const imgW = dimensions?.width || 640
  const imgH = dimensions?.height || 480

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, imgW, imgH)

    if (!component?.mask_url) return

    const maskImg = new Image()
    maskImg.crossOrigin = 'anonymous'
    maskImg.onload = () => {
      const off = document.createElement('canvas')
      off.width = imgW
      off.height = imgH
      const offCtx = off.getContext('2d')
      offCtx.drawImage(maskImg, 0, 0, imgW, imgH)
      const imgData = offCtx.getImageData(0, 0, imgW, imgH)
      const d = imgData.data
      const [r, g, b] = component.color_rgb || [181, 99, 71]
      for (let i = 0; i < d.length; i += 4) {
        if (d[i] > 127) {
          d[i] = r
          d[i + 1] = g
          d[i + 2] = b
          d[i + 3] = 155
        } else {
          d[i + 3] = 0
        }
      }
      ctx.putImageData(imgData, 0, 0)
    }
    maskImg.src = `${resolveMediaUrl(component.mask_url)}?t=${Date.now()}`
  }, [component, imgW, imgH])

  if (!component) return null

  const getCoords = (event) => {
    const canvas = canvasRef.current
    const rect = canvas.getBoundingClientRect()
    return {
      x: ((event.clientX - rect.left) / rect.width) * imgW,
      y: ((event.clientY - rect.top) / rect.height) * imgH,
    }
  }

  const paintCircle = (ctx, x, y) => {
    const [r, g, b] = component.color_rgb || [181, 99, 71]
    ctx.save()
    if (tool === 'erase') {
      ctx.globalCompositeOperation = 'destination-out'
      ctx.fillStyle = 'rgba(0,0,0,1)'
    } else {
      ctx.globalCompositeOperation = 'source-over'
      ctx.fillStyle = `rgba(${r}, ${g}, ${b}, 0.62)`
    }
    ctx.beginPath()
    ctx.arc(x, y, brushSize / 2, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()
  }

  const handlePointerDown = (event) => {
    const canvas = canvasRef.current
    if (!canvas) return
    canvas.setPointerCapture?.(event.pointerId)
    const ctx = canvas.getContext('2d')
    const pt = getCoords(event)
    drawingRef.current = true

    if (tool === 'box') {
      boxStartRef.current = pt
      snapshotRef.current = ctx.getImageData(0, 0, imgW, imgH)
    } else {
      paintCircle(ctx, pt.x, pt.y)
    }
  }

  const handlePointerMove = (event) => {
    if (!drawingRef.current) return
    const canvas = canvasRef.current
    const ctx = canvas.getContext('2d')
    const pt = getCoords(event)

    if (tool === 'box' && boxStartRef.current && snapshotRef.current) {
      ctx.putImageData(snapshotRef.current, 0, 0)
      const [r, g, b] = component.color_rgb || [181, 99, 71]
      const x = Math.min(boxStartRef.current.x, pt.x)
      const y = Math.min(boxStartRef.current.y, pt.y)
      const w = Math.abs(pt.x - boxStartRef.current.x)
      const h = Math.abs(pt.y - boxStartRef.current.y)
      ctx.fillStyle = `rgba(${r}, ${g}, ${b}, 0.62)`
      ctx.fillRect(x, y, w, h)
    } else {
      paintCircle(ctx, pt.x, pt.y)
    }
  }

  const handlePointerUp = () => {
    drawingRef.current = false
    boxStartRef.current = null
    snapshotRef.current = null
  }

  const handleClear = () => {
    const canvas = canvasRef.current
    if (!canvas) return
    canvas.getContext('2d').clearRect(0, 0, imgW, imgH)
  }

  const handleSave = () => {
    const canvas = canvasRef.current
    if (!canvas) return
    const srcData = canvas.getContext('2d').getImageData(0, 0, imgW, imgH)
    const outCanvas = document.createElement('canvas')
    outCanvas.width = imgW
    outCanvas.height = imgH
    const outCtx = outCanvas.getContext('2d')
    const outData = outCtx.createImageData(imgW, imgH)
    const s = srcData.data
    const d = outData.data
    for (let i = 0; i < s.length; i += 4) {
      const val = s[i + 3] > 20 ? 255 : 0
      d[i] = val
      d[i + 1] = val
      d[i + 2] = val
      d[i + 3] = 255
    }
    outCtx.putImageData(outData, 0, 0)
    const maskPngBase64 = outCanvas.toDataURL('image/png')
    onSaveMask(component.component, maskPngBase64)
  }

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="mask-modal"
        role="dialog"
        aria-modal="true"
        aria-label={`Correct region for ${component.label}`}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mask-modal__head">
          <div>
            <h2>Correct Detected Region: {component.label}</h2>
            <p>Paint, draw boxes, or erase directly over the house image to refine this mask.</p>
          </div>
          <button type="button" className="btn btn--outline btn--sm" onClick={onClose}>
            Cancel
          </button>
        </div>

        <div className="mask-modal__tools">
          <div className="segmented" role="group" aria-label="Mask editing tool">
            <button
              type="button"
              className={`segmented__btn${tool === 'add' ? ' is-active' : ''}`}
              onClick={() => setTool('add')}
            >
              Brush Add
            </button>
            <button
              type="button"
              className={`segmented__btn${tool === 'box' ? ' is-active' : ''}`}
              onClick={() => setTool('box')}
            >
              Draw Box
            </button>
            <button
              type="button"
              className={`segmented__btn${tool === 'erase' ? ' is-active' : ''}`}
              onClick={() => setTool('erase')}
            >
              Erase
            </button>
          </div>

          {tool !== 'box' ? (
            <label className="brush-control">
              <span>Brush: {brushSize}px</span>
              <input
                type="range"
                min="8"
                max="80"
                value={brushSize}
                onChange={(event) => setBrushSize(Number(event.target.value))}
              />
            </label>
          ) : null}

          <button type="button" className="btn btn--ghost btn--sm" onClick={handleClear}>
            Clear Mask
          </button>
        </div>

        <div className="mask-canvas-wrap">
          <img
            src={resolveMediaUrl(originalImageUrl)}
            alt="Original house for mask editing"
            className="mask-canvas-bg"
            draggable={false}
          />
          <canvas
            ref={canvasRef}
            width={imgW}
            height={imgH}
            className="mask-canvas-fg"
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
          />
        </div>

        <div className="mask-modal__foot">
          <span className="field-hint">
            Tip: Use &ldquo;Draw Box&rdquo; for windows, doors, or gates and &ldquo;Brush Add&rdquo; for walls or roofs.
          </span>
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={handleSave}
          >
            {busy ? 'Saving Mask...' : 'Save Corrected Region'}
          </button>
        </div>
      </div>
    </div>
  )
}
