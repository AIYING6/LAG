import React from 'react'

type SplashScreenProps = {
  onClose: () => void
}

export default function SplashScreen({ onClose }: SplashScreenProps) {
  const [isClosing, setIsClosing] = React.useState(false)

  const close = React.useCallback(() => {
    if (isClosing) return
    setIsClosing(true)
    window.setTimeout(onClose, 220)
  }, [isClosing, onClose])

  React.useEffect(() => {
    const onAnyKey = () => close()
    const onAnyPointer = () => close()

    window.addEventListener('keydown', onAnyKey, { capture: true })
    window.addEventListener('mousedown', onAnyPointer, { capture: true })
    window.addEventListener('touchstart', onAnyPointer, { capture: true, passive: true })

    return () => {
      window.removeEventListener('keydown', onAnyKey, { capture: true })
      window.removeEventListener('mousedown', onAnyPointer, { capture: true })
      window.removeEventListener('touchstart', onAnyPointer, { capture: true })
    }
  }, [close])

  return (
    <div
      className={[
        'fixed inset-0 z-[9999]',
        'flex items-center justify-center',
        'transition-opacity duration-200',
        isClosing ? 'opacity-0' : 'opacity-100',
      ].join(' ')}
      style={{
        backgroundImage: 'url(/splash-bg.jpg)',
        backgroundSize: 'cover',
        backgroundPosition: 'center',
      }}
      aria-label="启动页面"
    >
      {/* overlays */}
      <div className="absolute inset-0 bg-gradient-to-b from-black/35 via-black/25 to-black/40" />
      <div className="absolute inset-0 backdrop-blur-[2px]" />

      {/* content */}
      <div className="relative w-[min(920px,92vw)] px-4">
        <div className="text-center">
          <h1 className="text-3xl sm:text-4xl md:text-5xl font-bold tracking-wide text-white drop-shadow-[0_2px_10px_rgba(0,0,0,0.55)]">
            异构无人机群仿真验证平台
          </h1>

          <div className="mt-5 mx-auto h-px w-[min(620px,82vw)] bg-gradient-to-r from-transparent via-white/35 to-transparent" />

          <div className="mt-5 flex flex-col items-center gap-1 text-base sm:text-lg text-white/90 drop-shadow-[0_2px_10px_rgba(0,0,0,0.55)]">
            <div className="flex items-center gap-2">
              <span className="text-white/80">制作人：</span>
              <span className="font-semibold text-white">张晓辉、杨博</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-white/80 w-[3em]"> </span>
              <span className="font-semibold text-white">西安工业大学</span>
            </div>
          </div>

          <div className="mt-6 mx-auto h-px w-[min(620px,82vw)] bg-gradient-to-r from-transparent via-white/35 to-transparent" />

          <p className="mt-5 text-sm sm:text-base text-white/85 drop-shadow-[0_2px_10px_rgba(0,0,0,0.55)]">
            按任意键或点击鼠标进入
          </p>
        </div>

      </div>
    </div>
  )
}
