; Use or Lose Windows installer.
# -*- coding: utf-8 -*-
; Compile-time VERSION, NUMERIC_VERSION, SOURCE_DIR, OUTPUT_DIR, and PAYLOAD_INCLUDE
; are supplied by installer/package.py and the distribution workflow.
;
; I140-W: a destination that exists but is unregistered is adopted only when
; every surviving member independently matches this build's exact file list,
; sizes, and SHA-256 digests. Verified files stay in place; only missing
; files are published (never overwritten); the ownership record is committed
; last. Foreign, altered, or unverifiable content is refused without
; changing the folder. See PayloadIdentity.nsh and installer/package.py.
;
; I190-W: on the unregistered recovery path, unrecognized REGULAR files no
; longer refuse instantly - an interactive administrator gets one modal
; choice (delete / keep / cancel). Security-class failures (reparse points,
; streams, hard links, bad owner/DACL, unreadable objects, enumeration API
; failures) and silent /S runs still refuse exactly as before.

Unicode true
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "StrFunc.nsh"
${StrTok}
!include "nsDialogs.nsh"
!include "PayloadIdentity.nsh"

!ifndef VERSION
  !error "VERSION is required (for example /DVERSION=1.2.3)"
!endif
!ifndef NUMERIC_VERSION
  !error "NUMERIC_VERSION is required (for example /DNUMERIC_VERSION=1.2.3.0)"
!endif
!ifndef SOURCE_DIR
  !error "SOURCE_DIR is required and must point to the verified PyInstaller bundle"
!endif
!ifndef OUTPUT_DIR
  !error "OUTPUT_DIR is required"
!endif
!ifndef PAYLOAD_INCLUDE
  !error "PAYLOAD_INCLUDE is required (installer/package.py nsis-payload)"
!endif
!include "${PAYLOAD_INCLUDE}"

!ifndef SUITE
  !error "SUITE is required and must be gui or cli-mcp (for example /DSUITE=gui)"
!endif

; These checks complement package.py's pyproject-driven full validation and
; make a direct NSIS invocation fail clearly for the core applications.
; Required entry points are per-product (issue #225): the GUI installer
; requires the Qt applications, the CLI+MCP installer requires the MCP
; server, and neither requires the other product's executables.
!if ! /FileExists "${SOURCE_DIR}\use-or-lose.exe"
  !error "Required use-or-lose CLI is missing from SOURCE_DIR"
!endif
!if "${SUITE}" == "gui"
  !if ! /FileExists "${SOURCE_DIR}\UseOrLoseCalendar.exe"
    !error "Required Use or Lose Calendar executable is missing from SOURCE_DIR"
  !endif
  !if ! /FileExists "${SOURCE_DIR}\UseOrLoseAnalytics.exe"
    !error "Required Use or Lose Analytics executable is missing from SOURCE_DIR"
  !endif
!else if "${SUITE}" == "cli-mcp"
  !if ! /FileExists "${SOURCE_DIR}\use-or-lose-mcp.exe"
    !error "Required Use or Lose MCP executable is missing from SOURCE_DIR"
  !endif
!else
  !error "SUITE must be gui or cli-mcp"
!endif

!define PRODUCT_NAME "Use or Lose"
!define PRODUCT_PUBLISHER "Joshua Guthrie"
!define PRODUCT_URL "https://www.westmouthbay.com/UseOrLose-application/"
!define PRODUCT_REG_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
; Only uninstallers with this marker verify the full shortcut identity and
; the v4 verified-handle payload removal. The marker is committed last.
!define OWNERSHIP "UseOrLose-exact-payload-v4"
; nsDialogs ends its modal message loop when the outer wizard window
; receives WM_NOTIFY_OUTER_NEXT and its window procedure does not claim it.
; The INSTFILES page has no custom dialog, so the wizard returns 0 and
; nsDialogs destroys the modal dialog and exits Show. (WM_USER + 0x8,
; registered by the NSIS runtime; see Source/exehead/api.h.)
!define WM_NOTIFY_OUTER_NEXT 0x408
!define MUI_ABORTWARNING
!define MUI_ICON "..\..\assets\use-or-lose-icon.ico"
!define MUI_UNICON "..\..\assets\use-or-lose-icon.ico"

Name "${PRODUCT_NAME} ${VERSION}"
!if "${SUITE}" == "gui"
OutFile "${OUTPUT_DIR}\UseOrLose-Setup-${VERSION}-Windows-x64.exe"
!else
OutFile "${OUTPUT_DIR}\UseOrLose-CLI-MCP-Setup-${VERSION}-Windows-x64.exe"
!endif
InstallDir "$PROGRAMFILES64\UseOrLose"
BrandingText "Use or Lose"

VIProductVersion "${NUMERIC_VERSION}"
VIAddVersionKey /LANG=1033 "ProductName" "${PRODUCT_NAME}"
VIAddVersionKey /LANG=1033 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1033 "CompanyName" "${PRODUCT_PUBLISHER}"
VIAddVersionKey /LANG=1033 "Comments" "${PRODUCT_URL}"
VIAddVersionKey /LANG=1033 "FileDescription" "Use or Lose Setup"
VIAddVersionKey /LANG=1033 "LegalCopyright" "MIT License"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "English"

${UnStrStr}

!macro CheckDirectory DIRECTORY_SCOPE PATH
  Push "${PATH}"
  Call ${DIRECTORY_SCOPE}CheckDirectory
!macroend

!macro CheckVacant PATH
  Push "${PATH}"
  Call CheckVacant
!macroend

; Only the normal protected location is supported. Reject a /D override and
; reparse points before any payload, registry or shortcut changes. All payload
; parents are checked in ancestor-first order by the generated include.
!macro CheckDirectories PREFIX
  Function ${PREFIX}CheckDirectory
    Exch $0
    Push $1
    Push $2
    System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'
    Pop $2
    ${If} $1 <> -1
      IntOp $1 $1 & 0x410
      ${If} $1 <> 0x10
        !insertmacro Refuse "Not a regular directory: $0"
      ${EndIf}
    ${Else}
      ; Only ERROR_FILE_NOT_FOUND and ERROR_PATH_NOT_FOUND mean absent.
      ${If} $2 <> 2
      ${AndIf} $2 <> 3
        !insertmacro Refuse "Cannot verify directory: $0"
      ${EndIf}
    ${EndIf}
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd

  Function ${PREFIX}CheckLocation
    ${If} $INSTDIR != "$PROGRAMFILES64\UseOrLose"
      !insertmacro Refuse "Use or Lose setup supports only the normal Program Files location."
    ${EndIf}
    !insertmacro CheckDirectory "${PREFIX}" "$PROGRAMFILES64"
    !insertmacro CheckDirectory "${PREFIX}" "$INSTDIR"
    !insertmacro CheckDirectory "${PREFIX}" "$SMPROGRAMS"
    !insertmacro CheckDirectory "${PREFIX}" "$SMPROGRAMS\Use or Lose"
    !insertmacro CheckPayloadDirectories "${PREFIX}"
  FunctionEnd
!macroend
!insertmacro CheckDirectories ""
!insertmacro CheckDirectories "un."

Function CheckVacant
  Exch $0
  Push $1
  Push $2
  System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'
  Pop $2
  ${If} $1 <> -1
    !insertmacro Refuse "Setup will not replace an unowned file or directory: $0"
  ${EndIf}
  ${If} $2 <> 2
  ${AndIf} $2 <> 3
    !insertmacro Refuse "Cannot verify the destination: $0"
  ${EndIf}
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; OPEN_EXISTING, OPEN_REPARSE_POINT, and share reads only (no writes or renames).
!macro OpenShortcut PATH_ARG ACCESS RESULT
  System::Call 'kernel32::CreateFileW(w ${PATH_ARG}, i ${ACCESS}, i 1, p 0, i 3, i 0x00200000, p 0) p .${RESULT}'
!macroend

; Hash the entire .lnk data stream, not its resolved target or selected fields.
; Even a shortcut rewritten by the shell is left alone if its bytes changed.
; Input: open handle at offset zero. Output: 64 hex characters, or empty on
; failure. Only bounded, regular, singly linked files are accepted.
!macro ShortcutHashFunction PREFIX
  Function ${PREFIX}HashShortcut
    Exch $0
    Push $1
    Push $2
    Push $3
    Push $4
    Push $5
    Push $6
    StrCpy $1 ""
    System::Alloc 65536
    Pop $4
    ${If} $4 P= 0
      Goto hash_done
    ${EndIf}
    System::Call 'kernel32::GetFileInformationByHandle(p r0, p r4) i .r2'
    ${If} $2 = 0
      Goto free_file_buffer
    ${EndIf}
    ; BY_HANDLE_FILE_INFORMATION: attributes, skip times and volume serial,
    ; then size high DWORD, size low DWORD, and number of hard links.
    System::Call '*$4(i .r2, &v28, i .r3, i .r5, i .r6)'
    IntOp $2 $2 & 0x450 ; DIRECTORY | DEVICE | REPARSE_POINT
    ${If} $2 <> 0
    ${OrIf} $3 <> 0
    ${OrIf} $5 <= 0
    ${OrIf} $5 > 65536
    ${OrIf} $6 <> 1
      Goto free_file_buffer
    ${EndIf}
    System::Call 'kernel32::ReadFile(p r0, p r4, i r5, *i .r3, p 0) i .r2'
    ${If} $2 = 0
    ${OrIf} $3 <> $5
      Goto free_file_buffer
    ${EndIf}
    System::Alloc 32
    Pop $6
    ${If} $6 P<> 0
      System::Call 'crypt32::CryptHashCertificate2(w "SHA256", i 0, p 0, p r4, i r5, p r6, *i 32 .r3) i .r2'
      ${If} $2 <> 0
      ${AndIf} $3 = 32
        ; CRYPT_STRING_HEXRAW | CRYPT_STRING_NOCRLF
        System::Call 'crypt32::CryptBinaryToStringW(p r6, i 32, i 0x4000000c, w .r1, *i 65) i .r2'
        StrLen $3 $1
        ${If} $2 = 0
        ${OrIf} $3 <> 64
          StrCpy $1 ""
        ${EndIf}
      ${EndIf}
      System::Free $6
    ${EndIf}
    free_file_buffer:
      System::Free $4
    hash_done:
    StrCpy $0 $1
    Pop $6
    Pop $5
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Exch $0
  FunctionEnd
!macroend
!insertmacro ShortcutHashFunction ""
!insertmacro ShortcutHashFunction "un."

; Install only to vacant slots. Even a byte-identical pre-existing shortcut
; is not replaced or claimed. Hash the private staged link, never a file
; found at the destination, and record it only after a successful copy.
!macro InstallShortcut PATH EXE RECORD
  StrCpy $0 "${PATH}"
  System::Call 'kernel32::GetFileAttributesW(w r0) i .r1 ?e'
  Pop $2
  ${If} $1 = -1
  ${AndIf} $2 = 2
    InitPluginsDir
    ClearErrors
    CreateShortcut "$PLUGINSDIR\UseOrLose-shortcut.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}"
    ${IfNot} ${Errors}
      StrCpy $1 "$PLUGINSDIR\UseOrLose-shortcut.lnk"
      !insertmacro OpenShortcut r1 0x80000000 r2 ; GENERIC_READ
      StrCpy $3 ""
      ${If} $2 P<> -1
        Push $2
        Call HashShortcut
        Pop $3
        System::Call 'kernel32::CloseHandle(p r2)'
      ${EndIf}
      ${If} $3 != ""
        ; FAIL_IF_EXISTS | COPY_SYMLINK also refuses a dangling destination link.
        System::Call 'kernel32::CopyFileExW(w r1, w r0, p 0, p 0, p 0, i 0x801) i .r2'
        ${If} $2 <> 0
          WriteRegStr HKLM "${PRODUCT_REG_KEY}" "${RECORD}" "$3|$0"
        ${Else}
          DetailPrint "Could not create shortcut without replacing an existing item: $0"
        ${EndIf}
      ${Else}
        DetailPrint "Could not verify staged shortcut: $0"
      ${EndIf}
    ${Else}
      DetailPrint "Could not prepare shortcut: $0"
    ${EndIf}
    Delete "$PLUGINSDIR\UseOrLose-shortcut.lnk"
  ${Else}
    DetailPrint "Leaving shortcut location unchanged: $0"
  ${EndIf}
!macroend

!macro RemoveShortcut DIRECTORY FILE RECORD
  StrCpy $0 "${DIRECTORY}\${FILE}"
  ClearErrors
  ReadRegStr $1 HKLM "${PRODUCT_REG_KEY}" "${RECORD}"
  StrCpy $2 $1 "" 64
  ${IfNot} ${Errors}
  ${AndIf} $2 S== "|$0"
    !insertmacro CheckDirectory "un." "${DIRECTORY}"
    !insertmacro OpenShortcut r0 0x80010000 r2 ; GENERIC_READ | DELETE
    ${If} $2 P<> -1
      Push $2
      Call un.HashShortcut
      Pop $3
      ${If} $3 != ""
      ${AndIf} $1 S== "$3|$0"
        ; FileDispositionInfo marks the verified handle for deletion on close.
        ; DeleteFile is a one-byte BOOLEAN (the first byte of *i 1).
        System::Call 'kernel32::SetFileInformationByHandle(p r2, i 4, *i 1, i 1) i .r4'
        ${If} $4 = 0
          DetailPrint "Could not remove owned shortcut: $0"
        ${EndIf}
      ${Else}
        DetailPrint "Leaving changed or unverifiable shortcut: $0"
      ${EndIf}
      System::Call 'kernel32::CloseHandle(p r2)'
    ${EndIf}
  ${EndIf}
!macroend

; ---------------------------------------------------------------------------
; Unrecognized-file choice dialog (issue #190). A modal nsDialogs dialog
; inside SEC_CORE - not a wizard page - shown only on the unregistered
; recovery path when the collect pass found unrecognized regular files.
; One list, one global choice: delete / keep / cancel. The dialog caption
; rides the installer window title and is restored afterwards.
; ---------------------------------------------------------------------------

Function EndUnrecognizedChoice
  ; End the modal loop from a button handler. The INSTFILES page returns 0
  ; for WM_NOTIFY_OUTER_NEXT (no custom dialog), so nsDialogs destroys the
  ; dialog and exits Show without navigating the wizard anywhere.
  SendMessage $HWNDPARENT ${WM_NOTIFY_OUTER_NEXT} 0 0
FunctionEnd

Function OnChoiceDelete
  Pop $0
  StrCpy $RecoveryChoice 1
  !insertmacro AppendLogLine "installer choice: delete"
  Call EndUnrecognizedChoice
FunctionEnd

Function OnChoiceKeep
  Pop $0
  StrCpy $RecoveryChoice 2
  !insertmacro AppendLogLine "installer choice: keep"
  Call EndUnrecognizedChoice
FunctionEnd

Function OnChoiceCancel
  Pop $0
  StrCpy $RecoveryChoice 0
  !insertmacro AppendLogLine "installer choice: cancel"
  Call EndUnrecognizedChoice
FunctionEnd

Function ShowUnrecognizedChoice
  ; RecoveryChoice: 1 delete | 2 keep | 0 cancel (the safe default).
  Push $0
  Push $1
  Push $2
  Push $3
  Push $R0
  Push $R1
  Push $R4
  Push $R5
  Push $R6
  Push $R7
  Push $R8
  StrCpy $RecoveryChoice 0
  nsDialogs::Create 1018
  Pop $ChoiceDialog
  ${If} $ChoiceDialog == error
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
  ${EndIf}
  ; The dialog caption: the installer window title carries it while the
  ; modal is up, and is restored when the choice ends. ($R1 is the only
  ; scratch that survives the resize math and the list building below.)
  System::Call 'user32::GetWindowTextW(p $HWNDPARENT, w .R1, i ${NSIS_MAX_STRLEN})'
  System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w "Files this installer did not create")'
  ; Fixed dialog size in dialog units (300u wide from the 1018 template,
  ; 238u tall here) so the labels, the list, and all three buttons always
  ; fit on screen; the pixel height is converted through the dialog base
  ; units for per-DPI correctness.
  System::Alloc 16
  Pop $R8
  System::Call 'user32::GetWindowRect(p $ChoiceDialog, p R8)'
  System::Call '*$R8(i .R4, i .R5, i .R6, i .R7)'
  IntOp $R6 $R6 - $R4
  System::Free $R8
  System::Call 'user32::GetDialogBaseUnits() i .R4'
  IntOp $R5 $R4 >> 16
  IntOp $R4 $R5 * 238
  IntOp $R4 $R4 / 8
  System::Call 'user32::SetWindowPos(p $ChoiceDialog, p 0, i 0, i 0, i R6, i R4, i 0x16)'
  ; Heading and the data-safety note.
  ${NSD_CreateLabel} 8u 6u 284u 28u "There are files in the Use or Lose installation folder that this installer did not create and cannot verify. They are listed below. You can delete them, keep them, or cancel."
  Pop $0
  ${NSD_CreateLabel} 8u 36u 284u 24u "Your saved leave data is not affected. It is stored in a separate folder (%LOCALAPPDATA%\use-or-lose), not in this installation folder."
  Pop $0
  ; The read-only scrolling list: one line per file, wrapped, with a
  ; vertical scroll bar and a raised text limit for long lists.
  nsDialogs::CreateControl EDIT ${DEFAULT_STYLES}|${WS_TABSTOP}|${ES_MULTILINE}|${ES_READONLY}|${WS_VSCROLL}|${ES_AUTOVSCROLL}|${WS_BORDER} ${WS_EX_CLIENTEDGE} 8u 62u 284u 100u ""
  Pop $R0
  ${NSD_Edit_SetTextLimit} $R0 1048576
  ; Build the display text from the collected records: one line per file,
  ; naming the path, the comma-formatted size, and the full SHA-256.
  StrCpy $1 $RecoveryIssueList
  StrCpy $0 ""
  choice_build_list:
  StrLen $2 $1
  ${If} $2 = 0
    Goto choice_list_built
  ${EndIf}
  ${StrTok} $3 $1 "$\n" "0" "1"
  StrCpy $2 $3
  ${StrTok} $R9 $2 "|" "0" "1"
  ${StrTok} $R7 $2 "|" "0" "1"
  StrCpy $R8 $2
  StrCpy $3 $R9
  StrCpy $R9 $R7
  Call FormatSize
  StrCpy $R9 "$3 — $R9 bytes — SHA-256 $R8"
  ${If} $0 == ""
    StrCpy $0 $R9
  ${Else}
    StrCpy $0 "$0$\n$R9"
  ${EndIf}
  Goto choice_build_list
  choice_list_built:
  ${NSD_SetText} $R0 $0
  ; The uninstaller note. When the collected set contains the root
  ; Uninstall.exe, Keep is disabled below and this line says why.
  Call HasUninstallerIssue
  ${If} $R3 = 1
    ${NSD_CreateLabel} 8u 164u 284u 20u "The file Uninstall.exe cannot be kept — the installer must be able to trust it. Choose \"Delete\" or \"Cancel\"."
  ${Else}
    ${NSD_CreateLabel} 8u 164u 284u 20u ""
  ${EndIf}
  Pop $0
  ; The three choice buttons, stacked full width in the brief's order. The
  ; mandated button text cannot fit three-across inside the 300u dialog.
  ${NSD_CreateButton} 8u 186u 284u 14u "Delete the listed files and continue"
  Pop $R1
  ${NSD_OnClick} $R1 OnChoiceDelete
  ${NSD_CreateButton} 8u 202u 284u 14u "Keep the listed files and continue"
  Pop $R1
  ${NSD_OnClick} $R1 OnChoiceKeep
  ${If} $R3 = 1
    EnableWindow $R1 0
  ${EndIf}
  ${NSD_CreateButton} 8u 218u 284u 14u "Cancel install"
  Pop $R1
  ${NSD_OnClick} $R1 OnChoiceCancel
  nsDialogs::Show
  ; Restore the installer window caption.
  System::Call 'user32::SetWindowTextW(p $HWNDPARENT, w R1)'
  Pop $R8
  Pop $R7
  Pop $R6
  Pop $R5
  Pop $R4
  Pop $R1
  Pop $R0
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Delete every collected file, one verified handle at a time. The issue
; list is the only source of names; nothing is searched or recursed.
Function DeleteUnrecognizedFiles
  Push $0
  Push $1
  Push $2
  Push $3
  Push $R0
  Push $R7
  Push $R8
  Push $R9
  StrCpy $R0 $RecoveryIssueList
  delete_unrecognized_next:
  StrLen $0 $R0
  ${If} $0 = 0
    Goto delete_unrecognized_done
  ${EndIf}
  ${StrTok} $1 $R0 "$\n" "0" "1"
  ${StrTok} $R9 $1 "|" "0" "1"
  ${StrTok} $R7 $1 "|" "0" "1"
  StrCpy $R8 $1
  Call DeleteIssueFile
  Goto delete_unrecognized_next
  delete_unrecognized_done:
  Pop $R9
  Pop $R8
  Pop $R7
  Pop $R0
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; The keep choice: the collected records become the kept set, and every
; payload row whose installed path was kept gets the -1 sentinel in its
; verified-handle slot so publication skips it. The uninstaller slot is
; never kept: the choice dialog disables Keep whenever Uninstall.exe is
; listed, and nothing here writes that slot.
Function ApplyKeepChoice
  Push $0
  Push $1
  Push $2
  Push $9
  Push $R0
  Push $R7
  Push $R8
  Push $R9
  StrCpy $KeptSet $RecoveryIssueList
  !insertmacro KeepMatchingPayloadRows
  Pop $R9
  Pop $R8
  Pop $R7
  Pop $R0
  Pop $9
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Allocate a fresh protected sibling stage under Program Files, populate it
; with the payload and the freshly generated uninstaller, and verify the
; staged bytes. Outputs: $0 = stage path, $R5 = staged uninstaller size,
; $R6 = staged uninstaller SHA-256. An abandoned stage from a killed run is
; never reused or recursively cleaned.
Function PreparePayloadStage
  Push $R0
  Push $R1
  Push $R2
  Push $R3
  Push $R4
  Push $R7
  Push $R8
  Push $R9
  StrCpy $0 ""
  StrCpy $R5 0
  StrCpy $R6 ""
  System::Call 'ole32::CoInitializeEx(p 0, i 2)'
  StrCpy $R2 0
  stage_name_attempt:
  IntOp $R2 $R2 + 1
  ${If} $R2 > 3
    !insertmacro Refuse "Setup could not prepare a private staging folder. No files were changed."
  ${EndIf}
  System::Alloc 16
  Pop $R4
  ${If} $R4 = 0
    !insertmacro Refuse "Setup could not prepare a private staging folder. No files were changed."
  ${EndIf}
  System::Call 'ole32::CoCreateGuid(p R4) i .R7'
  System::Call 'ole32::StringFromGUID2(p R4, w .R0, i 40) i .R7'
  System::Free $R4
  StrCpy $0 "$PROGRAMFILES64\UseOrLose-stage$R0"
  ; Plain creation: a fresh GUID directory made by this process. Its
  ; contents are digest-verified before publication, so the stage root
  ; needs no special security descriptor, owner, or DACL - the protected-
  ; object proofs on the destination remain the real gate.
  System::Call 'kernel32::CreateDirectoryW(w r0, p 0) i .R7 ?e'
  Pop $R3
  ${If} $R7 = 0
    ${If} $R3 = 183
      Goto stage_name_attempt
    ${EndIf}
    !insertmacro Refuse "Setup could not prepare a private staging folder (create error $R3). No files were changed."
  ${EndIf}
  ; The stage root must be a plain directory (never a reparse point).
  System::Call 'kernel32::GetFileAttributesW(w r0) i .R7'
  IntOp $R7 $R7 & 0x410
  ${If} $R7 <> 0x10
    !insertmacro Refuse "Setup could not verify its private staging folder. No files were changed."
  ${EndIf}
  SetOutPath $0
  !insertmacro InstallPayload $0
  ${If} ${Errors}
    !insertmacro Refuse "Could not write the Use or Lose application payload."
  ${EndIf}
  !insertmacro I140TestPause "stage-write"
  SetOutPath $0
  WriteUninstaller "$0\Uninstall.exe"
  ${If} ${Errors}
    !insertmacro Refuse "Could not write the Use or Lose uninstaller."
  ${EndIf}
  StrCpy $R9 "$0\Uninstall.exe"
  StrCpy $R7 0
  Call OpenProtectedFile
  ${If} $R7 <> 1
    !insertmacro Refuse "Could not verify the Use or Lose uninstaller (check code $R7)."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $R3
  ${If} $R8 == ""
    System::Call 'kernel32::CloseHandle(p R3)'
    !insertmacro Refuse "Could not verify the Use or Lose uninstaller (hash marker: $R8)."
  ${EndIf}
  StrCpy $R5 $R7
  StrCpy $R6 $R8
  System::Call 'kernel32::CloseHandle(p R3)'
  DetailPrint "Prepared a private staging folder: $0"
  Pop $R9
  Pop $R8
  Pop $R7
  Pop $R4
  Pop $R3
  Pop $R2
  Pop $R1
  Pop $R0
FunctionEnd

Section "Use or Lose application files" SEC_CORE
  SectionIn RO
  SetShellVarContext all
  SetRegView 64

  ; 1. Acquire the product mutex before inspecting any state.
  Call AcquireProductMutex
  ${If} $R7 <> 0
    !insertmacro Refuse "Another Use or Lose setup or uninstall is still running. Close it and retry."
  ${EndIf}
  StrCpy $7 $R8

  ; Verified-handle table: one slot per payload row plus the uninstaller.
  System::Alloc ${PAYLOAD_HANDLE_BYTES}
  Pop $9
  ${If} $9 = 0
    !insertmacro Refuse "Setup could not prepare its payload verification table. No files were changed."
  ${EndIf}
  System::Call 'kernel32::RtlZeroMemory(p r9, i ${PAYLOAD_HANDLE_BYTES})'

  ; 2. Classify the existing registration with strict REG_SZ reads.
  StrCpy $R9 "Ownership"
  Call ReadProductValue
  StrCpy $4 $R8
  StrCpy $5 $R7
  StrCpy $R9 "InstallLocation"
  Call ReadProductValue
  StrCpy $3 $R8
  StrCpy $6 $R7
  ${If} $5 = 2
  ${OrIf} $6 = 2
    !insertmacro Refuse "Setup cannot read the existing Use or Lose registration (Ownership status $5, InstallLocation status $6). No files were changed."
  ${EndIf}
  StrCpy $8 0
  ${If} $4 == ""
    ; Unregistered: absent/empty marker with an absent, empty, or matching
    ; location. A crash during new registration therefore does not deadlock
    ; setup - the completed payload is recovered, never overwritten.
    ${If} $3 != ""
    ${AndIf} $3 != $INSTDIR
      !insertmacro Refuse "The installation folder is not the location registered for Use or Lose. No files were changed."
    ${EndIf}
  ${ElseIf} $4 == "UseOrLose-exact-payload-v1"
  ${OrIf} $4 == "UseOrLose-exact-payload-v2"
    !insertmacro Refuse "Setup cannot safely upgrade this older Use or Lose installer. No files were changed."
  ${ElseIf} $4 == "UseOrLose-exact-payload-v3"
    ${If} $3 != $INSTDIR
      !insertmacro Refuse "The installation folder is not the location registered for Use or Lose. No files were changed."
    ${EndIf}
    StrCpy $8 1
  ${ElseIf} $4 == "${OWNERSHIP}"
    ${If} $3 != $INSTDIR
      !insertmacro Refuse "The installation folder is not the location registered for Use or Lose. No files were changed."
    ${EndIf}
    StrCpy $8 2
  ${Else}
    !insertmacro Refuse "Setup cannot safely upgrade this Use or Lose installation. No files were changed."
  ${EndIf}

  ; 3. Preflight the protected location before the first destination write.
  ;    The optional Desktop shortcut section is the second installer section;
  ;    its directory is preflighted here only when that section is selected.
  Call CheckLocation
  SectionGetFlags 1 $R7
  IntOp $R7 $R7 & ${SF_SELECTED}
  ${If} $R7 <> 0
    !insertmacro CheckDirectory "" "$DESKTOP"
  ${EndIf}

  ; 4. Prepare and verify the private stage (payload plus fresh uninstaller).
  Call PreparePayloadStage
  !insertmacro VerifyStagedPayload $0

  ; 5. Finish the unregistered proof or remove the registered previous
  ;    install; run applicable vacancy checks; publish; verify; commit.
  ${If} $8 = 0
    ; Unregistered fresh or recovery install: prove every existing entry,
    ; retain the verified bytes, publish only what is missing. The collect
    ; pass records unrecognized regular files instead of refusing; when the
    ; set is empty the original verified-adoption path is byte-for-byte
    ; unchanged.
    StrCpy $StagePath $0
    !insertmacro VerifyRecoveryCollectTree
    ${If} $RecoveryIssueCount <> 0
      ; Every collected file was already written to the refusal log with
      ; its path, size, and SHA-256 (AppendIssue). Silent runs cannot ask,
      ; so they keep the existing instant refusal.
      ${If} ${Silent}
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
      ${EndIf}
      Call ShowUnrecognizedChoice
      ${If} $RecoveryChoice = 1
        ; Delete: verified-handle per-file deletes, then publish into the
        ; freed slots and re-verify.
        Call DeleteUnrecognizedFiles
        !insertmacro PublishPayload $0
        !insertmacro PublishUninstaller "$0\Uninstall.exe"
        !insertmacro ReleaseRecoveryHandles
        !insertmacro VerifyRecoveryTree
      ${ElseIf} $RecoveryChoice = 2
        ; Keep: leave the files, sentinel their payload rows, publish skips
        ; those rows, and the re-check tolerates the exact kept records.
        Call ApplyKeepChoice
        !insertmacro PublishPayload $0
        !insertmacro PublishUninstaller "$0\Uninstall.exe"
        !insertmacro ReleaseRecoveryHandles
        !insertmacro VerifyRecoveryTree
      ${Else}
        ; Cancel: nothing changed. Release the retained handles, clean this
        ; invocation's private stage, and abort with the refusal exit code.
        SetOutPath "$PROGRAMFILES64"
        !insertmacro ReleaseRecoveryHandles
        ClearErrors
        !insertmacro CleanupStage $StagePath
        SetErrorLevel 2
        Abort
      ${EndIf}
    ${Else}
      !insertmacro VerifyRecoveryTree
      !insertmacro PublishPayload $0
      !insertmacro PublishUninstaller "$0\Uninstall.exe"
      !insertmacro ReleaseRecoveryHandles
      !insertmacro VerifyRecoveryTree
    ${EndIf}
  ${ElseIf} $8 = 1
    ; Registered v3 upgrade: its previous exact-list uninstaller is run in
    ; place, exactly as before; no recovery handles may block its removal.
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\Uninstall.exe") i .R7'
    IntOp $R7 $R7 & 0x410
    ${If} $R7 <> 0
      !insertmacro Refuse "Cannot verify the previous Use or Lose uninstaller."
    ${EndIf}
    SetOutPath "$PROGRAMFILES64"
    ClearErrors
    ExecWait '"$INSTDIR\Uninstall.exe" /S _?=$INSTDIR' $R7
    ${If} ${Errors}
    ${OrIf} $R7 <> 0
      !insertmacro Refuse "Could not remove the previous Use or Lose payload. Close the application and retry."
    ${EndIf}
    Delete "$INSTDIR\Uninstall.exe"
    !insertmacro CheckPayloadSlots
    !insertmacro CheckVacant "$INSTDIR\Uninstall.exe"
    !insertmacro CreatePayloadDirectories
    !insertmacro PublishPayload $0
    !insertmacro PublishUninstaller "$0\Uninstall.exe"
    !insertmacro VerifyRecoveryTree
  ${Else}
    ; Registered v4 upgrade: verify the recorded uninstaller digest against
    ; the opened file, pin a read handle through ExecWait, then remove the
    ; prior uninstaller through a re-verified DELETE handle.
    StrCpy $R9 "UninstallerSha256"
    Call ReadProductValue
    ${If} $R7 <> 0
    ${OrIf} $R8 == ""
      !insertmacro Refuse "Cannot verify the previous Use or Lose uninstaller."
    ${EndIf}
    StrCpy $4 $R8
    StrCpy $R9 "$INSTDIR\Uninstall.exe"
    StrCpy $R7 0
    Call OpenProtectedFile
    ${If} $R7 <> 1
      !insertmacro Refuse "Cannot verify the previous Use or Lose uninstaller."
    ${EndIf}
    Push $R8
    StrCpy $R9 $R8
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= $4
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Cannot verify the previous Use or Lose uninstaller."
    ${EndIf}
    StrCpy $5 $R3
    SetOutPath "$PROGRAMFILES64"
    ClearErrors
    ExecWait '"$INSTDIR\Uninstall.exe" /S /UPGRADE _?=$INSTDIR' $R7
    ${If} ${Errors}
      System::Call 'kernel32::CloseHandle(p r5)'
      !insertmacro Refuse "Could not remove the previous Use or Lose payload (the uninstaller could not be started). Close the application and retry."
    ${ElseIf} $R7 <> 0
      System::Call 'kernel32::CloseHandle(p r5)'
      !insertmacro Refuse "Could not remove the previous Use or Lose payload (uninstaller exit $R7). Close the application and retry."
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p r5)'
    StrCpy $R9 "$INSTDIR\Uninstall.exe"
    StrCpy $R7 0x10000
    Call OpenProtectedFile
    ${If} $R7 <> 1
      !insertmacro Refuse "Could not remove the previous Use or Lose uninstaller. Close the application and retry."
    ${EndIf}
    Push $R8
    StrCpy $R9 $R8
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= $4
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Could not remove the previous Use or Lose uninstaller. Close the application and retry."
    ${EndIf}
    System::Call 'kernel32::SetFileInformationByHandle(p R3, i 4, *i 1, i 1) i .R7'
    System::Call 'kernel32::CloseHandle(p R3)'
    ${If} $R7 = 0
      !insertmacro Refuse "Could not remove the previous Use or Lose uninstaller. Close the application and retry."
    ${EndIf}
    !insertmacro CheckPayloadSlots
    !insertmacro CheckVacant "$INSTDIR\Uninstall.exe"
    !insertmacro CreatePayloadDirectories
    !insertmacro PublishPayload $0
    !insertmacro PublishUninstaller "$0\Uninstall.exe"
    ; Row-only post-publish verification: the folder is registered and
    ; owned, so confirm this build's payload bytes landed without refusing
    ; unrelated user files (which the upgrade deliberately leaves alone).
    !insertmacro VerifyPayloadTree
  ${EndIf}

  ; 6. Registration. The stable registry key is reused across releases, so
  ;    Windows Installed Apps treats upgrades as the same product.
  ;    QuietUninstallString enables management tools to perform the same
  ;    unattended uninstall tested in CI. Ownership is committed LAST among
  ;    the core registration writes, after InstallLocation and the digest.
  ClearErrors
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "StartMenuCalendar" ""
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "StartMenuAnalytics" ""
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "StartMenuUninstall" ""
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DesktopCalendar" ""
  ${If} ${Errors}
    !insertmacro Refuse "Could not initialize Use or Lose shortcut ownership records."
  ${EndIf}
  ClearErrors
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Publisher" "${PRODUCT_PUBLISHER}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "URLInfoAbout" "${PRODUCT_URL}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "HelpLink" "${PRODUCT_URL}"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "UninstallerSha256" "$R6"
  !if "${SUITE}" == "gui"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayIcon" "$INSTDIR\UseOrLoseCalendar.exe"
  !else
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayIcon" "$INSTDIR\use-or-lose.exe"
  !endif
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoRepair" 1
  !insertmacro I140TestPause "before-ownership"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership" "${OWNERSHIP}"
  ${If} ${Errors}
    !insertmacro Refuse "Could not record the Use or Lose installation."
  ${EndIf}

  ; 7. Shortcuts only after the ownership commit, as before. The GUI
  ;    shortcuts belong to the GUI product only; the CLI+MCP installer
  ;    ships no Qt applications to point at (issue #225).
  CreateDirectory "$SMPROGRAMS\Use or Lose"
  !if "${SUITE}" == "gui"
  !insertmacro InstallShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Calendar.lnk" "UseOrLoseCalendar.exe" "StartMenuCalendar"
  !insertmacro InstallShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Analytics.lnk" "UseOrLoseAnalytics.exe" "StartMenuAnalytics"
  !endif
  !insertmacro InstallShortcut "$SMPROGRAMS\Use or Lose\Uninstall Use or Lose.lnk" "Uninstall.exe" "StartMenuUninstall"

  ; 8. Restricted cleanup: this invocation's stage only, known file slots and
  ;    nonrecursive directory removal, with the working directory restored.
  !insertmacro ReleaseRecoveryHandles
  SetOutPath "$PROGRAMFILES64"
  ClearErrors
  !insertmacro CleanupStage $0
  ${If} ${Errors}
    DetailPrint "Left a private staging folder for cleanup: $0"
  ${EndIf}
SectionEnd

Section /o "Desktop shortcut" SEC_DESKTOP
  SetShellVarContext all
  ; Optional in the wizard and omitted by default during /S installation.
  ; GUI product only: the CLI+MCP installer has no Calendar executable.
  !if "${SUITE}" == "gui"
  !insertmacro CheckDirectory "" "$DESKTOP"
  !insertmacro InstallShortcut "$DESKTOP\Use or Lose Calendar.lnk" "UseOrLoseCalendar.exe" "DesktopCalendar"
  !endif
SectionEnd

LangString DESC_SEC_CORE ${LANG_ENGLISH} "Install Use or Lose and all packaged companion applications."
LangString DESC_SEC_DESKTOP ${LANG_ENGLISH} "Create a public Desktop shortcut for Use or Lose Calendar."
!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_CORE} $(DESC_SEC_CORE)
  !insertmacro MUI_DESCRIPTION_TEXT ${SEC_DESKTOP} $(DESC_SEC_DESKTOP)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetShellVarContext all
  SetRegView 64
  Call un.CheckLocation
  StrCpy $R9 "Ownership"
  Call un.ReadProductValue
  StrCpy $4 $R8
  StrCpy $5 $R7
  StrCpy $R9 "InstallLocation"
  Call un.ReadProductValue
  ${If} $5 = 2
  ${OrIf} $R7 = 2
    !insertmacro Refuse "This directory is not registered as an owned Use or Lose installation."
  ${EndIf}
  ${If} $4 != "${OWNERSHIP}"
  ${OrIf} $R8 != $INSTDIR
    !insertmacro Refuse "This directory is not registered as an owned Use or Lose installation."
  ${EndIf}
  StrCpy $R9 "UninstallerSha256"
  Call un.ReadProductValue
  ${If} $R7 <> 0
  ${OrIf} $R8 == ""
    !insertmacro Refuse "This installation does not identify its uninstaller. No files were changed."
  ${EndIf}
  StrCpy $6 $R8
  ; Only the elevated in-place child of a v4 upgrade (validated in-place
  ; execution plus the /UPGRADE switch) skips mutex acquisition: its parent
  ; holds the lock across ExecWait. A user-driven in-place uninstall still
  ; takes the lock like any other uninstaller.
  ${UnStrStr} $R8 $CMDLINE "/UPGRADE"
  ${If} $EXEDIR == $INSTDIR
  ${AndIf} $R8 != ""
  ${Else}
    Call un.AcquireProductMutex
    ${If} $R7 <> 0
      !insertmacro Refuse "Another Use or Lose setup or uninstall is still running. Close it and retry."
    ${EndIf}
  ${EndIf}
  SetOutPath "$PROGRAMFILES64"
  !insertmacro RemoveShortcut "$DESKTOP" "Use or Lose Calendar.lnk" "DesktopCalendar"
  !insertmacro RemoveShortcut "$SMPROGRAMS\Use or Lose" "Use or Lose Calendar.lnk" "StartMenuCalendar"
  !insertmacro RemoveShortcut "$SMPROGRAMS\Use or Lose" "Use or Lose Analytics.lnk" "StartMenuAnalytics"
  !insertmacro RemoveShortcut "$SMPROGRAMS\Use or Lose" "Uninstall Use or Lose.lnk" "StartMenuUninstall"
  RMDir "$SMPROGRAMS\Use or Lose"
  ; Verified-handle removal of the uninstaller's own embedded rows. A missing
  ; file is harmless, changed files and extras are left alone, and a
  ; still-owned locked file is a retryable removal error that preserves the
  ; registry record.
  StrCpy $R0 0
  !insertmacro RemovePayloadFiles un.
  ${If} $R0 <> 0
    !insertmacro Refuse "Could not remove the Use or Lose application payload. Close the application and retry."
  ${EndIf}
  !insertmacro RemovePayloadDirectories
  ; Remove the installed uninstaller through its own re-verified DELETE
  ; handle, unless this is an in-place upgrade child: the parent removes it
  ; after ExecWait and needs the directory to remain for publication.
  ${UnStrStr} $R8 $CMDLINE "/UPGRADE"
  ${If} $EXEDIR == $INSTDIR
  ${AndIf} $R8 != ""
  ${Else}
    StrCpy $R9 "$INSTDIR\Uninstall.exe"
    StrCpy $R7 0x10000
    Call un.OpenProtectedFile
    ${If} $R7 = 1
      Push $R8
      StrCpy $R9 $R8
      Call un.HashOpenFile
      Pop $R3
      ${If} $R8 S== $6
        System::Call 'kernel32::SetFileInformationByHandle(p R3, i 4, *i 1, i 1) i .R7'
        ${If} $R7 = 0
          System::Call 'kernel32::CloseHandle(p R3)'
          !insertmacro Refuse "Could not remove the Use or Lose uninstaller. Close the application and retry."
        ${EndIf}
      ${EndIf}
      System::Call 'kernel32::CloseHandle(p R3)'
    ${ElseIf} $R7 <> 0
      !insertmacro Refuse "Could not remove the Use or Lose uninstaller. Close the application and retry."
    ${EndIf}
  ${EndIf}
  ; A crash between the child's completion and the parent's registration
  ; leaves an unregistered but complete folder, which the next setup run
  ; recovers through its exact-byte proof.
  DeleteRegKey HKLM "${PRODUCT_REG_KEY}"
  ${UnStrStr} $R8 $CMDLINE "/UPGRADE"
  ${If} $EXEDIR == $INSTDIR
  ${AndIf} $R8 != ""
  ${Else}
    RMDir "$INSTDIR"
  ${EndIf}
  SetErrorLevel 0
SectionEnd

!insertmacro OpenVerifiedDirectory ""
!insertmacro OpenProtectedFile ""
!insertmacro CheckProtectedObject ""
!insertmacro CheckProtectedAcl ""
!insertmacro HashOpenFile "AtStart"

Function HashOpenFile
  ; Publication reuses verified handles whose first hash left them at EOF.
  System::Call 'kernel32::SetFilePointer(p R9, i 0, p 0, i 0) i .R8'
  ${If} $R8 = 0
    Call AtStartHashOpenFile
  ${Else}
    StrCpy $R8 ""
    StrCpy $R7 0
  ${EndIf}
FunctionEnd

!insertmacro ReadProductValue ""
!insertmacro AcquireProductMutex ""
!insertmacro OpenProtectedFile "un."
!insertmacro CheckProtectedObject "un."
!insertmacro CheckProtectedAcl "un."
!insertmacro HashOpenFile "un."
!insertmacro ReadProductValue "un."
!insertmacro AcquireProductMutex "un."
