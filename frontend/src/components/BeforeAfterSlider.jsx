import { useRef, useState } from 'react'

export default function BeforeAfterSlider({ beforeSrc, afterSrc, beforeAlt, afterAlt }) {
  const [mode, setMode] = useState('slider')
  const [position, setPosition] = useState(50)
  const containerRef = useRef(null)
  const draggingRef = useRef(false)

  const updateFromClientX = (clientX) => {
    const rect = containerRef.current?.getBoundingClientRect()
    if (!rect || rect.width <= 0) return
    const pct = ((clientX - rect.left) / rect.width) * 100
    setPosition(Math.min(100, Math.max(0, Math.round(pct))))
  }

  const handlePointerDown = (event) => {
    draggingRef.current = true
    event.currentTarget.setPointerCapture?.(event.pointerId)
    updateFromClientX(event.clientX)
  }

  const handlePointerMove = (event) => {
    if (!draggingRef.current) return
    updateFromClientX(event.clientX)
  }

  const handlePointerUp = () => {
    draggingRef.current = false
  }

  return (
    <div className="comparator">
      <div className="comparator__toolbar">
        <div className="segmented" role="group" aria-label="Comparison view mode">
          <button
            type="button"
            className={`segmented__btn${mode === 'slider' ? ' is-active' : ''}`}
            onClick={() => setMode('slider')}
          >
            Interactive Slider
          </button>
          <button
            type="button"
            className={`segmented__btn${mode === 'side-by-side' ? ' is-active' : ''}`}
            onClick={() => setMode('side-by-side')}
          >
            Side by Side
          </button>
        </div>

        {mode === 'slider' ? (
          <div className="comparator__range-wrap">
            <label htmlFor="compare-range" className="comparator__range-label">
              Reveal: {position}%
            </label>
            <input
              id="compare-range"
              type="range"
              min="0"
              max="100"
              value={position}
              onChange={(event) => setPosition(Number(event.target.value))}
              className="comparator__range"
            />
          </div>
        ) : null}
      </div>

      {mode === 'slider' ? (
        <div
          ref={containerRef}
          className="compare-stage"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerUp}
        >
          <img src={afterSrc} alt={afterAlt} className="compare-stage__img" draggable={false} />
          <div
            className="compare-stage__before"
            style={{ clipPath: `inset(0 ${100 - position}% 0 0)` }}
          >
            <img src={beforeSrc} alt={beforeAlt} className="compare-stage__img" draggable={false} />
          </div>

          <span className="compare-badge compare-badge--left">Before</span>
          <span className="compare-badge compare-badge--right">After</span>

          <div
            className="compare-divider"
            style={{ left: `${position}%` }}
            aria-hidden="true"
          >
            <span className="compare-divider__handle">⇄</span>
          </div>
        </div>
      ) : (
        <div className="compare-grid">
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Original Exterior</figcaption>
            <img src={beforeSrc} alt={beforeAlt} className="compare-card__img" />
          </figure>
          <figure className="compare-card">
            <figcaption className="compare-card__caption">Renovated Design</figcaption>
            <img src={afterSrc} alt={afterAlt} className="compare-card__img" />
          </figure>
        </div>
      )}
    </div>
  )
}
