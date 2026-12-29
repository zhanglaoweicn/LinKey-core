import OfflinePilot from '@/components/tutor/OfflinePilot'
export default function OfflineLab() {
  return (
    <div className="lt-page">
      <h1 className="lt-h1">离线实验室</h1>
      <p className="lt-sub">点一个实验，拖动滑块看看会发生什么。准备断网时，先展开「管理离线包」检查缓存。</p>
      <OfflinePilot manager />
    </div>
  )
}
