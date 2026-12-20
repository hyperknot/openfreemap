// Shared hard-linked file: do not rename or move this file.
// If unavoidable, update /Users/user/Documents/dev/_smalls/shared_duplicates/config.jsonc.

/** @type {import('prettier').Config} */
export default {
  printWidth: 100,
  proseWrap: 'never',
  semi: false,
  singleQuote: true,
  overrides: [
    {
      files: ['**/*.json5'],
      options: { parser: 'jsonc' },
    },
  ],
}
