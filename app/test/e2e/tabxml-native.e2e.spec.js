'use strict'
// Native Electron smoke: original basic tones, not an external song.
// E2E savePath is restricted by main.js to temporary files with the correct suffix.
const { test, expect, _electron: electron } = require('@playwright/test')
const path = require('node:path')
const os = require('node:os')
const fs = require('node:fs')
const { makeWavBuffer } = require('./make-wav')
const APP_DIR = path.resolve(__dirname, '../..')

test('native Electron IPC exports strict TAB MusicXML without Guitar Pro', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'earpaper-tab-native-'))
  let app
  try {
    const wav = path.join(dir, 'ギター 練習.wav')
    const output = path.join(dir, '楽譜 TAB.musicxml')
    fs.writeFileSync(wav, makeWavBuffer({ seconds: 4 }))
    app = await electron.launch({ args: [APP_DIR], env: { ...process.env, EARPAPER_E2E: '1' } })
    const win = await app.firstWindow()
    await expect(win.locator('#extra-export-buttons [data-extra="tabxml"]')).toHaveCount(1)
    const saved = await win.evaluate(({ wav, output }) => window.earpipe.exportExtra(wav, 'tabxml', output), { wav, output })
    expect(saved).toBe(output)
    const xml = fs.readFileSync(output, 'utf8')
    expect(xml).toMatch(/<score-partwise/)
    expect(xml).toMatch(/<string>\d+<\/string>/)
    expect(xml).toMatch(/<fret>\d+<\/fret>/)
    expect(xml).toMatch(/<duration>\d+<\/duration>/)
    // Exercise the actual renderer -> preload -> IPC -> Python argument path
    // with a distinct setup; do not reuse the default XML.
    const custom = path.join(dir, 'ギター カポ2.musicxml')
    await expect(win.locator('#tabxml-capo')).toHaveValue('0')
    await expect(win.locator('#tabxml-tuning')).toHaveValue('40,45,50,55,59,64')
    const configured = await win.evaluate(({ wav, custom }) =>
      window.earpipe.exportExtra(wav, 'tabxml', custom, null, null, false,
        { tuning: [38,45,50,55,59,64], capo: 2, maxFret: 22 }), { wav, custom })
    expect(configured).toBe(custom)
    const customXml = fs.readFileSync(custom, 'utf8')
    expect(customXml).toMatch(/<capo>2<\/capo>/)
    expect(customXml).toMatch(/<staff-tuning line="1">\s*<tuning-step>D<\/tuning-step>/)
    expect(customXml).toMatch(/<fret>\d+<\/fret>/)
    expect(fs.readdirSync(dir).some(name => name.endsWith('.gp5'))).toBe(false)
  } finally {
    if (app) await app.close()
    fs.rmSync(dir, { recursive: true, force: true })
  }
})
