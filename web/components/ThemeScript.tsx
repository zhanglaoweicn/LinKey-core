import {
  DEFAULT_UI_LAYOUT,
  UI_LAYOUT_ATTRIBUTE,
  UI_LAYOUT_STORAGE_KEY,
} from "@/lib/ui-layout";

/**
 * ThemeScript - Initializes theme from localStorage before React hydration
 * This prevents the flash of wrong theme on page load.
 *
 * Must be a Server Component: in Next.js / React 19, <script> tags rendered
 * by Client Components are inert on the client. Rendering it from the server
 * inlines the snippet into the SSR HTML so the browser executes it before
 * hydration.
 *
 * LinkTutor（2026-11-18）：/tutor 路由锁定「学习作战台」暖纸主题，不读取
 * 全局主题、不跟随系统深色；其它路由维持原有逻辑。否则深色主题会漏进
 * 学生端的画布/讲题等旧组件（家长 PIN 键盘曾因此深底深字）。
 */
export default function ThemeScript() {
  const themeScript = `
    (function() {
      try {
        const d = document.documentElement;
        const path = window.location.pathname || '';
        if (path === '/tutor/lock') d.setAttribute('data-lk-start', '');
        const isTutor = path === '/tutor' || path.startsWith('/tutor/');

        d.classList.remove('dark', 'theme-glass', 'theme-snow');

        if (isTutor) {
          d.setAttribute('data-lt-theme', 'paper');
          d.style.colorScheme = 'light';
        } else {
          d.removeAttribute('data-lt-theme');
          const stored = localStorage.getItem('deeptutor-theme');

          if (stored === 'dark') {
            d.classList.add('dark');
          } else if (stored === 'glass') {
            d.classList.add('dark', 'theme-glass');
          } else if (stored === 'snow') {
            d.classList.add('theme-snow');
          } else if (stored === 'light') {
            // already clean → :root Cream palette
          } else if (window.matchMedia('(prefers-color-scheme: dark)').matches) {
            // Missing/system/unrecognized: paint the OS palette for this load
            // only. Do not freeze it into localStorage.
            d.classList.add('dark');
          } else {
            d.classList.add('theme-snow');
          }
        }
      } catch (e) {
        /* localStorage / matchMedia may be unavailable */
      }

      // UI layout tokens (see lib/ui-layout.ts) must also paint before React.
      try {
        const layout = localStorage.getItem('${UI_LAYOUT_STORAGE_KEY}');
        document.documentElement.setAttribute(
          '${UI_LAYOUT_ATTRIBUTE}',
          layout === 'classic' || layout === 'modern' ? layout : '${DEFAULT_UI_LAYOUT}',
        );
      } catch (e) {
        document.documentElement.setAttribute('${UI_LAYOUT_ATTRIBUTE}', '${DEFAULT_UI_LAYOUT}');
      }
    })();
  `;

  return (
    <script
      dangerouslySetInnerHTML={{ __html: themeScript }}
      suppressHydrationWarning
    />
  );
}
