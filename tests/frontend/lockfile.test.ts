import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const here = path.dirname(fileURLToPath(import.meta.url))
const frontendDir = path.resolve(here, '..', '..', 'frontend')

interface LockEntry {
  version?: string
  resolved?: string
  optional?: boolean
  os?: string[]
  cpu?: string[]
  dependencies?: Record<string, string>
  optionalDependencies?: Record<string, string>
  devDependencies?: Record<string, string>
}

interface Lockfile {
  lockfileVersion: number
  packages: Record<string, LockEntry>
}

interface PackageJson {
  dependencies?: Record<string, string>
  devDependencies?: Record<string, string>
}

const lock = JSON.parse(
  fs.readFileSync(path.join(frontendDir, 'package-lock.json'), 'utf8'),
) as Lockfile
const pkg = JSON.parse(
  fs.readFileSync(path.join(frontendDir, 'package.json'), 'utf8'),
) as PackageJson

const packages = lock.packages

/**
 * Resolves a dependency edge the way Node does, walking up the nested
 * `node_modules` chain of the lockfile's `packages` map.
 */
function resolveEdge(from: string, name: string): string | null {
  let base = from
  for (;;) {
    const candidate = base ? `${base}/node_modules/${name}` : `node_modules/${name}`
    if (packages[candidate]) return candidate
    if (!base) return null
    const cut = base.lastIndexOf('/node_modules/')
    base = cut === -1 ? '' : base.slice(0, cut)
  }
}

describe('frontend lockfile', () => {
  it('is a v3 lockfile with a root entry', () => {
    expect(lock.lockfileVersion).toBe(3)
    expect(packages['']).toBeDefined()
  })

  it('matches the dependencies declared in package.json', () => {
    const root = packages['']
    expect(root.dependencies).toEqual(pkg.dependencies ?? {})
    expect(root.devDependencies).toEqual(pkg.devDependencies ?? {})
  })

  it('marks every platform-specific binary package optional', () => {
    const platformEntries = Object.entries(packages).filter(
      ([, entry]) => entry.os !== undefined || entry.cpu !== undefined,
    )
    expect(platformEntries.length).toBeGreaterThan(0)

    // npm reads this flag from the lockfile to decide whether a package may be
    // skipped on the current platform. Without it `npm ci` aborts with
    // EBADPLATFORM instead of skipping the foreign binaries.
    const notOptional = platformEntries
      .filter(([, entry]) => entry.optional !== true)
      .map(([key]) => key)
    expect(notOptional).toEqual([])
  })

  it('keeps the esbuild and rollup binaries for the linux x64 runner', () => {
    expect(packages['node_modules/@esbuild/linux-x64']).toBeDefined()
    expect(packages['node_modules/@rollup/rollup-linux-x64-gnu']).toBeDefined()
  })

  it('resolves every dependency and optionalDependency edge', () => {
    const unresolved: string[] = []
    for (const [from, entry] of Object.entries(packages)) {
      const edges = { ...entry.dependencies, ...entry.optionalDependencies }
      for (const name of Object.keys(edges)) {
        if (!resolveEdge(from, name)) {
          unresolved.push(`${from || '<root>'} -> ${name}`)
        }
      }
    }
    expect(unresolved).toEqual([])
  })

  it('pins a version and a tarball for every installed package', () => {
    const incomplete = Object.entries(packages)
      .filter(([key]) => key !== '')
      .filter(([, entry]) => !entry.version || !entry.resolved)
      .map(([key]) => key)
    expect(incomplete).toEqual([])
  })
})
