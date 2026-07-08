# Source Language Selection Design

## Goal

Add a source-language selector to the primary Qt interface so each dubbing job can explicitly use Chinese, English, or automatic detection. Automatic detection chooses one primary language for the entire video.

## User Interface

The Qt dubbing screen adds an **Ngôn ngữ đầu vào** dropdown with:

- **Tiếng Trung** (`zh`)
- **Tiếng Anh** (`en`)
- **Tự động** (`auto`)

The default remains Chinese to preserve the current behavior. Tk and Web interfaces are outside this change.

## Data Flow

The selected value is stored on `DubbingRequest`, making language selection specific to each job rather than changing global application configuration.

During analysis:

1. The pipeline passes `zh` or `en` to faster-whisper for explicit selections.
2. For `auto`, the pipeline omits Whisper's language argument.
3. Whisper's detected language is captured once and used as the primary language for the entire video.
4. The resolved language is passed to translation and contextual analysis.
5. The requested and resolved source languages are recorded in the analysis manifest.

## Translation

Google translation uses:

- `zh-CN` for resolved language `zh`
- `en` for resolved language `en`
- The resolved Whisper language for automatic detection
- `vi` as the target in all cases

Translation cache keys include the source and target languages so existing Chinese translations cannot be incorrectly reused for English text.

Qwen receives a source-aware instruction for Chinese-to-Vietnamese or English-to-Vietnamese translation. If automatic detection returns another language, the prompt describes that language code without claiming it is Chinese or English.

## Compatibility and Errors

- Existing callers that do not specify a source language continue to use Chinese.
- Explicit Chinese and English selections do not depend on Whisper's detected-language result.
- Automatic mode fails with a clear error if Whisper does not provide a usable detected language.
- Existing uncommitted workspace changes are preserved.

## Testing

Tests cover:

- Qt state/request mapping for all dropdown values.
- Whisper receiving `zh`, `en`, or no forced language.
- Automatic mode returning the detected primary language.
- Pipeline propagation of the requested and resolved language.
- Google translator source mapping and language-specific cache keys.
- Qwen source-aware instructions.
- Backward-compatible Chinese defaults.

