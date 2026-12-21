/** A single write in diff.json: overwrite bytes at hexadecimal position pos. */
export interface DiffItem {
  pos: string
  bytes: number[]
}

export type RomProfileId = 'rev0' | 'rev1'

export interface RomProfile {
  id: RomProfileId
  label: string
  sha256: string
  diffFile: 'diff.json' | 'diff-rev1.json'
}

export const ROM_PROFILES: readonly RomProfile[] = [
  {
    id: 'rev0',
    label: '日版 Rev 0',
    sha256: 'df4c388a4f900b9a1eca038db591533864d9dbb98c00f41ad076b5b55c877538',
    diffFile: 'diff.json',
  },
  {
    id: 'rev1',
    label: '日版 Rev 1',
    sha256: '8b38c03b9b4e5caafc5421429ba1072228a172fc54a4833731f3ea8d417e1e80',
    diffFile: 'diff-rev1.json',
  },
]

export async function sha256Hex(buffer: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', buffer)
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

export function findProfileByHash(hash: string): RomProfile | undefined {
  const normalized = hash.toLowerCase()
  return ROM_PROFILES.find(profile => profile.sha256 === normalized)
}

/**
 * Apply a binary diff to the original ROM entirely in the browser.
 * The input buffer is never modified.
 */
export function applyDiff(romBuffer: ArrayBuffer, diff: DiffItem[]): Uint8Array {
  const rom = new Uint8Array(romBuffer)
  const out = new Uint8Array(rom)

  for (const item of diff) {
    const pos = Number.parseInt(item.pos, 16)
    const bytes = item.bytes
    if (!Number.isFinite(pos) || pos < 0 || pos + bytes.length > out.length) {
      throw new Error(
        `补丁越界: pos=${item.pos}, len=${bytes.length}, romLen=${out.length}`,
      )
    }
    for (let i = 0; i < bytes.length; i++) {
      const value = bytes[i]
      if (value === undefined || !Number.isInteger(value) || value < 0 || value > 0xff) {
        throw new Error(`补丁数据无效: pos=${item.pos}, index=${i}`)
      }
      out[pos + i] = value
    }
  }

  return out
}
