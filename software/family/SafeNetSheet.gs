// Use a dedicated, private spreadsheet. One receiver owns the SafeNet tab.
function doPost(e) {
  const config = PropertiesService.getScriptProperties()
  const secret = config.getProperty('SAFENET_SHEET_KEY')
  const body = JSON.parse(e.postData.contents)
  if (!secret || secret.length < 32 || body.secret !== secret) throw Error('Unauthorized')
  const {start, rows, header} = body
  if (!Number.isSafeInteger(start) || start < 2 || !Array.isArray(rows) ||
      !rows.length || rows.length > 200 || header[0] !== 'row_id' ||
      rows.some(row => row.length !== header.length || !row[0])) throw Error('Invalid batch')
  const lock = LockService.getScriptLock()
  lock.waitLock(10000)
  try {
    const book = SpreadsheetApp.openById(config.getProperty('SAFENET_SHEET_ID'))
    const sheet = book.getSheetByName('SafeNet') || book.insertSheet('SafeNet')
    if (!sheet.getLastRow()) {
      sheet.getRange(1, 1, 1, header.length).setValues([header])
      sheet.setFrozenRows(1)
    }
    const columns = sheet.getRange(1, 1, 1, header.length).getValues()[0]
    if (JSON.stringify(columns) !== JSON.stringify(header) || start > sheet.getLastRow()+1)
      throw Error('Unexpected sheet structure')
    const extra = start + rows.length - 1 - sheet.getMaxRows()
    if (extra > 0) sheet.insertRowsAfter(sheet.getMaxRows(), extra)
    const ids = sheet.getRange(start, 1, rows.length, 1).getValues()
    if (ids.some(([id], i) => id !== '' && id !== rows[i][0])) throw Error('Row conflict')
    sheet.getRange(start, 1, rows.length, 3).setNumberFormat('@')
    sheet.getRange(start, 1, rows.length, header.length).setValues(rows)
    SpreadsheetApp.flush()
    return ContentService.createTextOutput(JSON.stringify({last:rows[rows.length-1][0]}))
      .setMimeType(ContentService.MimeType.JSON)
  } finally {
    lock.releaseLock()
  }
}
