import OfflinePilot from '@/components/tutor/OfflinePilot'
export default function OfflineLab() {
  return (
    <div className="lt-page">
      <h1 className="lt-h1">微课与实验</h1>
      <p className="lt-sub">三节物理微课和配套实验已内置。无需联网、密钥或下载，直接选课即可开始。</p>
      <OfflinePilot manager />
    </div>
  )
}
