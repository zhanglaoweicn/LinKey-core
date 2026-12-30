import OfflinePilot from '@/components/tutor/OfflinePilot'
export default function OfflineLab() {
  return (
    <div className="lt-page">
      <h1 className="lt-h1">微课与实验</h1>
      <p className="lt-sub">已内置六节物理微课，包含三个基础实验和三个变量实验。无需联网、密钥或下载，直接选课即可开始。</p>
      <OfflinePilot manager />
    </div>
  )
}
