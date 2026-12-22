import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

const here = path.dirname(fileURLToPath(import.meta.url))
const fromFrontend = (target: string) => path.resolve(here, target)
const packageDir = (name: string) => path.resolve(here, 'node_modules', name)

// Every UI test lives under tests/frontend at the repository root, so the
// include glob and the setup file point one level up. The test files sit
// outside frontend/, therefore the packages they import directly are aliased
// to this package's node_modules.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      react: packageDir('react'),
      'react-dom': packageDir('react-dom'),
      'react-router-dom': packageDir('react-router-dom'),
      '@testing-library/react': packageDir('@testing-library/react'),
      '@testing-library/user-event': packageDir('@testing-library/user-event'),
      '@testing-library/jest-dom': packageDir('@testing-library/jest-dom'),
    },
  },
  server: {
    fs: {
      allow: [fromFrontend('..')],
    },
  },
  test: {
    environment: 'jsdom',
    globals: false,
    css: false,
    setupFiles: [fromFrontend('../tests/frontend/setup.ts')],
    include: [fromFrontend('../tests/frontend/**/*.test.{ts,tsx}')],
    restoreMocks: true,
  },
})
