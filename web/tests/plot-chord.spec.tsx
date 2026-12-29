import { fireEvent, render, screen, cleanup } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { PlotDiagram } from '@/components/homework/DiagramRenderer/plot'

afterEach(cleanup)
it('reveals intersections and midpoint without losing the original curve', () => {
  const {container} = render(<PlotDiagram spec={{
    kind: 'plot', xRange: [-5,5], yRange: [-1,5],
    series: [
      {label:'y=x²', points:[[-2,4],[0,0],[2,4]]},
      {label:'y=4', points:[[-2,4],[2,4]]},
    ],
    crossings:[[-2,4],[2,4]], chordLineIndex:1,
  }}/>)
  fireEvent.click(screen.getByText('观察曲线'))
  expect(container.querySelectorAll('path')).toHaveLength(1)
  fireEvent.click(screen.getByText('显示交点'))
  expect(container.querySelectorAll('path')).toHaveLength(2)
  expect(screen.getByText(/两交点约为/).textContent).toContain('(-2, 4)')
  fireEvent.click(screen.getByText('验证中点'))
  expect(screen.getByText(/弦中点/).textContent).toContain('(0, 4)')
})
