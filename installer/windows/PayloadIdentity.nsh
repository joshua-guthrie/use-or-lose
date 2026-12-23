# -*- coding: utf-8 -*-
; Use or Lose installer identity helpers (issue #140, I140-W).
;
; Shared by the installer and its uninstaller through the ${PREFIX} macro
; pattern ("un." for the uninstaller). Every helper uses only released
; Windows APIs through System::Call - never an executable from PATH.
;
; Register conventions (documented per function):
;   $R9 = input path or handle
;   $R7 = input flags / output status
;   $R8 = output handle or string
; Status codes returned in $R7:
;   0 = the named object does not exist (open helpers only)
;   1 = success
;   2 = the object exists but cannot be verified or is unacceptable
;   3 = an internal Windows API failure (always treated as a refusal)
;
; Verification model: a protected destination is adopted only when every
; surviving member independently matches this build's exact expectations -
; literal names, sizes, SHA-256 bytes, type, link count, streams, and a
; protected owner/DACL. Nothing is ever accepted by name alone.

; ---------------------------------------------------------------------------
; Unrecognized-file choice state (issue #190). The generated per-parent
; verification functions push and pop every register, so state that must
; survive across them lives in named /GLOBAL variables:
;   RecoveryIssueList = newline-joined "path|size|sha256" lines
;   KeptSet           = the kept records, same line format (the keep choice)
;   RecoveryChoice    = 1 delete | 2 keep | 0 cancel (the safe default)
; ---------------------------------------------------------------------------
Var /GLOBAL RecoveryCollect
Var /GLOBAL RecoveryIssueList
Var /GLOBAL RecoveryIssueCount
Var /GLOBAL RecoveryChoice
Var /GLOBAL KeptSet
Var /GLOBAL StagePath
Var /GLOBAL ChoiceDialog

!macro Refuse REASON
  DetailPrint "${REASON}"
  ; Diagnostic trail: silent runs (CI, management tools) cannot see the
  ; MessageBox, so the reason is also written to a temp file. Append, so a
  ; parent setup run does not erase its child uninstaller's refusal.
  FileOpen $0 "$TEMP\UseOrLose-setup-refusal.txt" a
  FileWrite $0 "${REASON}$\r$\n"
  FileClose $0
  MessageBox MB_OK|MB_ICONSTOP "${REASON}" /SD IDOK
  SetErrorLevel 2
  Abort
!macroend

; Append one diagnostic line to the refusal log and the install detail list
; without aborting (the unrecognized-file trail, issue #190).
!macro AppendLogLine TEXT
  Push $0
  DetailPrint "${TEXT}"
  FileOpen $0 "$TEMP\UseOrLose-setup-refusal.txt" a
  FileWrite $0 "${TEXT}$\r$\n"
  FileClose $0
  Pop $0
!macroend

; ---------------------------------------------------------------------------
; Unrecognized-file choice helpers (issue #190). Only plain, protected,
; regular files are ever collected or deleted: reparse points, streams,
; hard links, bad owner/DACL, and unreadable objects still refuse instantly
; through the same protected-object proof (I140 boundary, CR-H04).
; ---------------------------------------------------------------------------

; Append one collected entry to the issue list, the refusal log, and the
; detail list. Input: $R9 = full path, $R7 = exact size, $R8 = SHA-256.
Function AppendIssue
  Push $0
  ${If} $RecoveryIssueCount > 0
    StrCpy $RecoveryIssueList "$RecoveryIssueList$\n"
  ${EndIf}
  StrCpy $RecoveryIssueList "$RecoveryIssueList$R9|$R7|$R8"
  IntOp $RecoveryIssueCount $RecoveryIssueCount + 1
  !insertmacro AppendLogLine "unrecognized: $R9 (size $R7, sha256 $R8)"
  Pop $0
FunctionEnd

; Record one kept matched-name file in the log and the detail list.
; Input: $R9 = kept path.
Function KeptDetail
  !insertmacro AppendLogLine "kept: $R9 — the update's same-named file was not installed"
FunctionEnd

; Open, prove, and hash one entry that the enumeration classified as a
; plain file by attributes. Any proof failure refuses instantly (the entry
; is never collected and never deletable). Input: $R9 = full path.
; Output: $R7 = exact size, $R8 = 64 lowercase hex SHA-256; $R9 restored.
Function CollectUnrecognized
  Push $0
  Push $1
  Push $R9
  StrCpy $1 $R9
  StrCpy $R7 0
  Call OpenProtectedFile
  ${If} $R7 <> 1
    Pop $R9
    Pop $1
    Pop $0
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder (unexpected entry '$1'). No files were changed."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $0
  System::Call 'kernel32::CloseHandle(p r0)'
  ${If} $R8 == ""
    Pop $R9
    Pop $1
    Pop $0
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder (unexpected entry '$1'). No files were changed."
  ${EndIf}
  Pop $R9
  Pop $1
  Pop $0
FunctionEnd

; Is the entry at $R9 an exact kept record? The kept set holds the same
; "path|size|sha256" lines as the issue list; the path compares
; case-insensitively, the size and digest digits exactly. Input: $R9 = full
; path, $R7 = size, $R8 = SHA-256. Output: $R3 = 1 kept | 0 not; $R7/$R8
; preserved for the caller's refusal message. The callers run inside the
; generated enumeration, where $R3 is the entry flag that is no longer read.
Function IsKept
  Push $0
  Push $1
  Push $2
  Push $3
  Push $R7
  Push $R8
  StrCpy $R3 0
  StrCpy $1 $KeptSet
  iskept_loop:
  StrLen $0 $1
  ${If} $0 = 0
    Goto iskept_done
  ${EndIf}
  ${StrTok} $0 $1 "$\n" "0" "1"
  ${StrTok} $2 $0 "|" "0" "1"
  ${If} $2 == $R9
    ${StrTok} $3 $0 "|" "0" "1"
    ${If} $3 S== $R7
    ${AndIf} $0 S== $R8
      StrCpy $R3 1
      Goto iskept_done
    ${EndIf}
  ${EndIf}
  Goto iskept_loop
  iskept_done:
  Pop $R8
  Pop $R7
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Does the kept set name the path in $R9 (case-insensitive)? Used by the
; keep choice to sentinel exactly the payload rows whose installed file the
; administrator chose to leave in place. Output: $R3 = 1 kept | 0 not.
Function IsKeptPath
  Push $0
  Push $1
  Push $2
  Push $3
  StrCpy $R3 0
  StrCpy $1 $KeptSet
  iskeptpath_loop:
  StrLen $0 $1
  ${If} $0 = 0
    Goto iskeptpath_done
  ${EndIf}
  ${StrTok} $0 $1 "$\n" "0" "1"
  ${StrTok} $2 $0 "|" "0" "1"
  ${If} $2 == $R9
    StrCpy $R3 1
    Goto iskeptpath_done
  ${EndIf}
  Goto iskeptpath_loop
  iskeptpath_done:
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Format a decimal digit string with comma thousands separators, for the
; dialog list lines ("8,165,937 bytes"). Input: $R9 = digits. Output: $R9.
Function FormatSize
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  StrCpy $0 $R9
  StrCpy $R9 ""
  StrCpy $4 0
  StrLen $2 $0
  formatsize_loop:
  IntOp $2 $2 - 1
  ${If} $2 < 0
    Goto formatsize_done
  ${EndIf}
  StrCpy $3 $0 1 $2
  StrCpy $R9 "$3$R9"
  IntOp $4 $4 + 1
  IntOp $1 $4 % 3
  ${If} $2 > 0
  ${AndIf} $1 = 0
    StrCpy $R9 ",$R9"
  ${EndIf}
  Goto formatsize_loop
  formatsize_done:
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Does the collected list contain the root Uninstall.exe? The choice dialog
; disables Keep when it does. Output: $R3 = 1 present | 0 absent.
Function HasUninstallerIssue
  Push $0
  Push $1
  Push $2
  Push $3
  StrCpy $R3 0
  StrCpy $1 $RecoveryIssueList
  hasuninstaller_loop:
  StrLen $0 $1
  ${If} $0 = 0
    Goto hasuninstaller_done
  ${EndIf}
  ${StrTok} $0 $1 "$\n" "0" "1"
  ${StrTok} $2 $0 "|" "0" "1"
  ${If} $2 == "$INSTDIR\Uninstall.exe"
    StrCpy $R3 1
    Goto hasuninstaller_done
  ${EndIf}
  Goto hasuninstaller_loop
  hasuninstaller_done:
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; Delete one collected file with a verified handle (the CR-H04 delete path).
; The file is re-opened with GENERIC_READ|DELETE, re-proven as the same
; plain protected file with the recorded size and SHA-256 (TOCTOU guard),
; and only then marked FileDispositionInfo on that same handle. Nothing is
; ever deleted by path. Input: $R9 = path, $R7 = recorded size, $R8 =
; recorded SHA-256. Output: $R7 = 1 deleted | 0 already missing; refusals
; abort the install.
Function DeleteIssueFile
  Push $0
  Push $1
  Push $2
  Push $3
  StrCpy $1 $R9
  StrCpy $2 $R7
  StrCpy $3 $R8
  StrCpy $R7 0x10000
  Call OpenProtectedFile
  ${If} $R7 = 0
    StrCpy $R7 0
    Goto delete_issue_done
  ${ElseIf} $R7 <> 1
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder ($1). No files were changed."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $0
  ${If} $R8 S!= $3
  ${OrIf} $R7 <> $2
    System::Call 'kernel32::CloseHandle(p r0)'
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder ($1 changed while setup was asking). No files were changed."
  ${EndIf}
  System::Call 'kernel32::SetFileInformationByHandle(p r0, i 4, *i 1, i 1) i .R4'
  System::Call 'kernel32::CloseHandle(p r0)'
  ${If} $R4 = 0
    !insertmacro Refuse "Setup could not remove an unrecognized file: $1"
  ${EndIf}
  StrCpy $R7 1
  delete_issue_done:
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; ---------------------------------------------------------------------------
; Recovery enumeration state. The generated per-parent verification functions
; push every register before use and pop it back before returning, so these
; conventions are private to that generated code:
;   $R0 = FindFirstFileW/FindNextFileW handle (-1 when the parent is absent
;         or empty)
;   $R1 = WIN32_FIND_DATAW buffer (0 when not allocated)
;   $R2 = primary name (cFileName) of the current entry
;   $R3 = 1 while entries remain to be matched
;   $R4 = verified parent directory handle (0 when absent)
;   $R5 = staged uninstaller size (read only)
;   $R6 = staged uninstaller SHA-256 (read only)
;   $R7/$R8 = helper results and scratch
;   $R9 = matched flag, then the child path once a row matches
; ---------------------------------------------------------------------------

!macro VerifyRecoveryPush
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  Push $5
  Push $6
  Push $7
  Push $8
  Push $9
  Push $R0
  Push $R1
  Push $R2
  Push $R3
  Push $R4
  Push $R5
  Push $R6
  Push $R7
  Push $R8
  Push $R9
!macroend

!macro VerifyRecoveryPop
  Pop $R9
  Pop $R8
  Pop $R7
  Pop $R6
  Pop $R5
  Pop $R4
  Pop $R3
  Pop $R2
  Pop $R1
  Pop $R0
  Pop $9
  Pop $8
  Pop $7
  Pop $6
  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
!macroend

; Open, verify, and enumerate one literal parent directory. A missing parent
; means every expected member of it is missing; an empty parent has nothing
; to match. Only ERROR_FILE_NOT_FOUND / ERROR_PATH_NOT_FOUND mean absent;
; ERROR_NO_MORE_FILES ends a FindNextFileW enumeration; anything else fails.
!macro BeginRecoveryParent DIRPATH SEARCHPATH
  StrCpy $R0 -1
  StrCpy $R1 0
  StrCpy $R3 0
  StrCpy $R4 0
  StrCpy $R9 "${DIRPATH}"
  Call OpenVerifiedDirectory
  ${If} $R7 = 0
    ; the parent is absent: every expected member of it is missing
  ${ElseIf} $R7 = 1
    StrCpy $R4 $R8
    System::Alloc 592
    Pop $R1
    ${If} $R1 = 0
      !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
    ${EndIf}
    System::Call 'kernel32::FindFirstFileW(w "${SEARCHPATH}", p R1) p .R0 ?e'
    Pop $R7
    ${If} $R0 P= -1
      ${If} $R7 <> 2
      ${AndIf} $R7 <> 3
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
      ${EndIf}
      StrCpy $R0 -1
    ${Else}
      ; cFileName follows the 44-byte fixed header: pad with &v44 and
      ; read the bounded WCHAR array member (&w260), comma-separated
      ; like the object check's &v28 (the System plugin treats &iN as
      ; an N-byte integer, not padding, and unbounded w has no offset).
      System::Call '*$R1(&v44, &w260 .R2)'
      StrCpy $R3 1
    ${EndIf}
  ${Else}
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder (${DIRPATH}). No files were changed."
  ${EndIf}
!macroend

!macro EndRecoveryParent
  ${If} $R0 P<> -1
    System::Call 'kernel32::FindClose(p R0)'
  ${EndIf}
  ${If} $R1 P<> 0
    System::Free $R1
  ${EndIf}
  ${If} $R4 P<> 0
    System::Call 'kernel32::CloseHandle(p R4)'
  ${EndIf}
!macroend

!macro RecoveryAdvance LOOP DONE
  ; FindNextFileW returns a BOOL: nonzero means a next entry was read.
  ; Only a zero return is a failure, and then 18 (ERROR_NO_MORE_FILES)
  ; is the expected end of the enumeration.
  System::Call 'kernel32::FindNextFileW(p R0, p R1) i .R7 ?e'
  Pop $R8
  ${If} $R7 = 0
    ${If} $R8 <> 18
      !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
    ${EndIf}
    Goto ${DONE}
  ${EndIf}
  ; cFileName follows the 44-byte fixed header; &v44 pads, &w260 reads
  ; the bounded WCHAR array, comma-separated like the object check.
  System::Call '*$R1(&v44, &w260 .R2)'
  Goto ${LOOP}
!macroend

; A primary name that matches no generated row is a foreign entry. Matching
; is literal and case-sensitive, so case variants and short (8.3) names are
; also foreign. Anything that is not a plain regular file stays the existing
; instant refusal; a plain regular file is collected (collect mode) or
; tolerated only as an exact kept record (verify mode). PARENT is the
; display label for the refusal message; PARENTPATH is the real parent path
; used to open the entry.
!macro RecoveryUnmatchedCheck PARENT PARENTPATH
  ${If} $R9 == ""
    ${If} $R2 != "."
    ${AndIf} $R2 != ".."
      Push $R6
      StrCpy $R7 "${PARENTPATH}\$R2"
      System::Call 'kernel32::GetFileAttributesW(w R7) i .R8 ?e'
      Pop $R6
      ${If} $R8 = -1
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder (unexpected entry '$R2' in ${PARENT}). No files were changed."
      ${EndIf}
      IntOp $R8 $R8 & 0x450
      ${If} $R8 <> 0
        ; a directory, device, or reparse point: never collected or deleted
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder (unexpected entry '$R2' in ${PARENT}). No files were changed."
      ${EndIf}
      ; Restore the staged uninstaller digest before the helper calls: the
      ; root enumeration still needs $R5/$R6 for its Uninstall.exe row.
      Pop $R6
      ; A plain regular file by attributes. The protected-object proof
      ; re-verifies through an OPEN_REPARSE_POINT handle and fails closed
      ; for anything else (streams, hard links, bad owner/DACL).
      Push $R4
      Push $R5
      Push $R6
      StrCpy $R9 "${PARENTPATH}\$R2"
      Call CollectUnrecognized
      Pop $R6
      Pop $R5
      Pop $R4
      ${If} $RecoveryCollect = 1
        Call AppendIssue
      ${Else}
        Call IsKept
        ${If} $R3 <> 1
          !insertmacro Refuse "Setup cannot verify the files already in the installation folder (unexpected entry '$R2' in ${PARENT}). No files were changed."
        ${EndIf}
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

; One expected file row: exact literal name, size, and SHA-256. A verified
; existing file is retained by handle (share read only) so its bytes cannot
; change before commit. A matched name with different bytes is collected in
; collect mode (the #156 class) and, in verify mode, tolerated only when it
; is an exact kept record.
!macro RecoveryFileRow FILEPATH NAME SIZE DIGEST OFFSET
  ${If} $R9 == ""
    ${If} $R2 S== "${NAME}"
      StrCpy $R9 "${FILEPATH}"
      StrCpy $R7 0
      Call OpenProtectedFile
      ${If} $R7 <> 1
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
      ${EndIf}
      Push $R8
      StrCpy $R9 $R8
      Call HashOpenFile
      Pop $0
      ${If} $R8 S!= "${DIGEST}"
      ${OrIf} $R7 <> ${SIZE}
        System::Call 'kernel32::CloseHandle(p r0)'
        ${If} $RecoveryCollect = 1
          StrCpy $R9 "${FILEPATH}"
          Call AppendIssue
        ${Else}
          Push $R4
          Push $R5
          Push $R6
          StrCpy $R9 "${FILEPATH}"
          Call IsKept
          Pop $R6
          Pop $R5
          Pop $R4
          ${If} $R3 = 1
            !insertmacro AppendLogLine "kept: ${FILEPATH} — the update's same-named file was not installed"
          ${Else}
            !insertmacro Refuse "Setup cannot verify the files already in the installation folder (hash $R8 size $R7 vs ${DIGEST}/${SIZE}). No files were changed."
          ${EndIf}
        ${EndIf}
      ${Else}
        IntOp $1 $9 + ${OFFSET}
        System::Call '*$1(i r0)'
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

; One expected directory row, recursing into that directory's own generated
; verification function. The verified ancestors stay open (share read only)
; while their children are inspected.
!macro RecoveryDirRow FILEPATH NAME NEXT
  ${If} $R9 == ""
    ${If} $R2 S== "${NAME}"
      StrCpy $R9 "${FILEPATH}"
      Call OpenVerifiedDirectory
      ${If} $R7 <> 1
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
      ${EndIf}
      System::Call 'kernel32::CloseHandle(p R8)'
      Call VerifyRecoveryDirectory_${NEXT}
    ${EndIf}
  ${EndIf}
!macroend

; Root only: an existing unregistered Uninstall.exe is kept only when it
; byte-matches this build's freshly generated uninstaller (size and SHA-256
; in $R5/$R6). A different, foreign, or truncated uninstaller is collected
; in collect mode (the dialog then offers delete or cancel only) and is a
; refusal in verify mode.
!macro RecoveryUninstallerRow FILEPATH
  ${If} $R9 == ""
    ${If} $R2 S== "Uninstall.exe"
      StrCpy $R9 "${FILEPATH}"
      StrCpy $R7 0
      Call OpenProtectedFile
      ${If} $R7 <> 1
        !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
      ${EndIf}
      Push $R8
      StrCpy $R9 $R8
      Call HashOpenFile
      Pop $0
      ${If} $R8 S!= $R6
      ${OrIf} $R7 <> $R5
        System::Call 'kernel32::CloseHandle(p r0)'
        ${If} $RecoveryCollect = 1
          StrCpy $R9 "${FILEPATH}"
          Call AppendIssue
        ${Else}
          !insertmacro Refuse "Setup cannot verify the files already in the installation folder (hash $R8 vs $R6, size $R7 vs $R5). No files were changed."
        ${EndIf}
      ${Else}
        IntOp $1 $9 + ${PAYLOAD_UNINSTALLER_SLOT}
        System::Call '*$1(i r0)'
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend

; ---------------------------------------------------------------------------
; Publication helpers. Files are verified in the private stage, flushed,
; closed, and moved into the destination with MoveFileExW (write-through,
; same volume, never replacing). A late-occupied slot is a failed
; publication, never an overwrite.
; ---------------------------------------------------------------------------

!macro VerifyStagedRow FILEPATH SIZE DIGEST
  StrCpy $R9 "${FILEPATH}"
  StrCpy $R7 0
  Call OpenProtectedFile
  ${If} $R7 <> 1
    !insertmacro Refuse "Could not verify the prepared Use or Lose application payload. No files were changed."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $R3
  ${If} $R8 S!= "${DIGEST}"
  ${OrIf} $R7 <> ${SIZE}
    System::Call 'kernel32::CloseHandle(p R3)'
    !insertmacro Refuse "Could not verify the prepared Use or Lose application payload (hash $R8 size $R7 vs ${DIGEST}/${SIZE}). No files were changed."
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p R3)'
!macroend

; Post-publish row verification for a registered upgrade: open each installed
; payload file through the verified protected open, hash it, and compare the
; exact size and SHA-256. Unlike the recovery tree, this never enumerates the
; directory and never refuses an entry that matches no row: the folder is
; already registered and owned, and unrelated user files are left alone.
!macro VerifyPayloadRow FILEPATH SIZE DIGEST
  StrCpy $R9 "${FILEPATH}"
  StrCpy $R7 0
  Call OpenProtectedFile
  ${If} $R7 <> 1
    !insertmacro Refuse "Setup cannot verify the installed Use or Lose application payload (${FILEPATH}). No files were changed."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $R3
  ${If} $R8 S!= "${DIGEST}"
  ${OrIf} $R7 <> ${SIZE}
    System::Call 'kernel32::CloseHandle(p R3)'
    !insertmacro Refuse "Setup cannot verify the installed Use or Lose application payload (${FILEPATH}: hash $R8 size $R7 vs ${DIGEST}/${SIZE}). No files were changed."
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p R3)'
!macroend

!macro PublishRow STAGEFILE DESTFILE SIZE DIGEST OFFSET
  IntOp $5 $9 + ${OFFSET}
  System::Call '*$5(i .R4)'
  ${If} $R4 P= -1
    ; The 0xFFFFFFFF (-1) kept-slot sentinel (issue #190): the administrator
    ; chose to keep the unrecognized file at this path, so this build's
    ; same-named file is not installed over it.
  ${ElseIf} $R4 <> 0
    ; A verified existing member is retained in place; its identity is
    ; rechecked through the retained handle before commit.
    Push $R4
    StrCpy $R9 $R4
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= "${DIGEST}"
    ${OrIf} $R7 <> ${SIZE}
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Setup cannot verify the files already in the installation folder (publish hash $R8 size $R7 vs ${DIGEST}/${SIZE}). No files were changed."
    ${EndIf}
  ${Else}
    ; The slot was vacant at verification; it must still be vacant.
    System::Call 'kernel32::GetFileAttributesW(w "${DESTFILE}") i .R7 ?e'
    Pop $R2
    ${If} $R7 <> -1
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose application payload (${DESTFILE} already present). Run setup again to complete the installation."
    ${EndIf}
    ${If} $R2 <> 2
    ${AndIf} $R2 <> 3
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose application payload (${DESTFILE} check error $R2). Run setup again to complete the installation."
    ${EndIf}
    StrCpy $R9 "${STAGEFILE}"
    StrCpy $R7 0
    Call OpenProtectedFile
    ${If} $R7 <> 1
      !insertmacro Refuse "Could not verify the prepared Use or Lose application payload. No files were changed."
    ${EndIf}
    Push $R8
    StrCpy $R9 $R8
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= "${DIGEST}"
    ${OrIf} $R7 <> ${SIZE}
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Could not verify the prepared Use or Lose application payload. No files were changed."
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p R3)'
    ; MOVEFILE_WRITE_THROUGH only: same volume, no replace, no copy
    ; fallback; the flag also flushes the moved file to disk.
    System::Call 'kernel32::MoveFileExW(w "${STAGEFILE}", w "${DESTFILE}", i 0x8) i .R7 ?e'
    Pop $R4
    ${If} $R7 = 0
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose application payload (move ${DESTFILE} error $R4). Run setup again to complete the installation."
    ${EndIf}
  ${EndIf}
!macroend

!macro PublishUninstaller STAGEFILE
  IntOp $5 $9 + ${PAYLOAD_UNINSTALLER_SLOT}
  System::Call '*$5(i .R4)'
  ${If} $R4 P= -1
    ; The 0xFFFFFFFF (-1) sentinel must never reach the uninstaller slot:
    ; ApplyKeepChoice never writes it there and the choice dialog disables
    ; Keep whenever Uninstall.exe is listed. A sentinel here would leave
    ; the ownership digest pointing at bytes that are not at the path, so
    ; it is an internal-consistency refusal, not a skip.
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
  ${ElseIf} $R4 <> 0
    ; the verified existing uninstaller is retained in place
    Push $R4
    StrCpy $R9 $R4
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= $R6
    ${OrIf} $R7 <> $R5
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
    ${EndIf}
  ${Else}
    System::Call 'kernel32::GetFileAttributesW(w "$INSTDIR\Uninstall.exe") i .R7 ?e'
    Pop $R2
    ${If} $R7 <> -1
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose uninstaller. Run setup again to complete the installation."
    ${EndIf}
    ${If} $R2 <> 2
    ${AndIf} $R2 <> 3
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose uninstaller. Run setup again to complete the installation."
    ${EndIf}
    StrCpy $R9 "${STAGEFILE}"
    StrCpy $R7 0
    Call OpenProtectedFile
    ${If} $R7 <> 1
      !insertmacro Refuse "Could not verify the prepared Use or Lose uninstaller. No files were changed."
    ${EndIf}
    Push $R8
    StrCpy $R9 $R8
    Call HashOpenFile
    Pop $R3
    ${If} $R8 S!= $R6
    ${OrIf} $R7 <> $R5
      System::Call 'kernel32::CloseHandle(p R3)'
      !insertmacro Refuse "Could not verify the prepared Use or Lose uninstaller. No files were changed."
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p R3)'
    System::Call 'kernel32::MoveFileExW(w "${STAGEFILE}", w "$INSTDIR\Uninstall.exe", i 0x8) i .R7 ?e'
    Pop $R4
    ${If} $R7 = 0
      !insertmacro Refuse "Setup could not finish publishing the Use or Lose uninstaller (move error $R4). Run setup again to complete the installation."
    ${EndIf}
  ${EndIf}
!macroend

; Verified-handle removal for the uninstaller's own embedded rows. Missing
; files are harmless; changed files are left alone; a present-but-locked or
; unverifiable file sets $R0 so the caller keeps the registry record.
!macro RemoveRow PREFIX DESTFILE SIZE DIGEST
  StrCpy $R9 "${DESTFILE}"
  StrCpy $R7 0x10000
  Call ${PREFIX}OpenProtectedFile
  ${If} $R7 = 1
    Push $R8
    StrCpy $R9 $R8
    Call ${PREFIX}HashOpenFile
    Pop $R3
    ${If} $R8 S== "${DIGEST}"
    ${AndIf} $R7 = ${SIZE}
      System::Call 'kernel32::SetFileInformationByHandle(p R3, i 4, *i 1, i 1) i .R4'
      ${If} $R4 = 0
        StrCpy $R0 1
        DetailPrint "Could not remove an owned Use or Lose file that is in use: ${DESTFILE}"
      ${EndIf}
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p R3)'
  ${ElseIf} $R7 <> 0
    StrCpy $R0 1
    DetailPrint "Could not verify an owned Use or Lose file: ${DESTFILE}"
  ${EndIf}
!macroend

; Missing expected directories are created ancestor-first; their already
; checked protected parent supplies the inheritable ACL, and every created
; directory is opened and verified before use. Nothing is created through
; SetOutPath inside the live tree.
!macro CreateMissingDirectory PATH
  ; The macro processor strips the quotes from the passed parameter, so the
  ; path must be re-quoted here: an unquoted StrCpy truncates at the first
  ; space and the verified open would target the wrong path.
  StrCpy $R9 "${PATH}"
  Call OpenVerifiedDirectory
  ${If} $R7 = 0
    System::Call 'kernel32::CreateDirectoryW(w "${PATH}", p 0) i .R7 ?e'
    Pop $3
    ${If} $R7 = 0
      !insertmacro Refuse "Setup could not create the Use or Lose installation directory: ${PATH} (create error $3)"
    ${EndIf}
    StrCpy $R9 "${PATH}"
    Call OpenVerifiedDirectory
    ${If} $R7 <> 1
      !insertmacro Refuse "Setup cannot verify the files already in the installation folder (${PATH}). No files were changed."
    ${EndIf}
    System::Call 'kernel32::CloseHandle(p R8)'
  ${ElseIf} $R7 = 1
    System::Call 'kernel32::CloseHandle(p R8)'
  ${Else}
    !insertmacro Refuse "Setup cannot verify the files already in the installation folder. No files were changed."
  ${EndIf}
!macroend

; Compile-time-only fault points for the native I140 fixture harness. The
; define is only valid for the 9.140.0 fixture build and expands to nothing
; in every normal or release build.
!ifdef I140_TEST_PAUSE
  !if "${VERSION}" != "9.140.0"
    !error "I140_TEST_PAUSE is a test-fixture-only define and requires VERSION=9.140.0"
  !endif
  !macro I140TestPause POINT
    System::Call 'kernel32::CreateEventW(p 0, i 1, i 0, w "Local\UseOrLose-I140-${POINT}-arm") p .R0'
    System::Call 'kernel32::CreateEventW(p 0, i 1, i 0, w "Local\UseOrLose-I140-${POINT}-reached") p .R1'
    System::Call 'kernel32::SetEvent(p R1)'
    System::Call 'kernel32::WaitForSingleObject(p R0, i 3000)'
    System::Call 'kernel32::CloseHandle(p R0)'
    System::Call 'kernel32::CloseHandle(p R1)'
  !macroend
!else
  !macro I140TestPause POINT
  !macroend
!endif

; ---------------------------------------------------------------------------
; Open helpers.
; ---------------------------------------------------------------------------

!macro OpenVerifiedDirectory PREFIX
  Function ${PREFIX}OpenVerifiedDirectory
    ; in:  $R9 = directory path
    ; out: $R8 = handle (0 when not opened), $R7 = 0 missing | 1 verified | 2/3 refusal
    Push $0
    Push $1
    StrCpy $R8 0
    ; OPEN_EXISTING with BACKUP_SEMANTICS and OPEN_REPARSE_POINT, share read
    ; only. READ_CONTROL is requested so the protected-object proof can read
    ; the owner/DACL through the handle (GetSecurityInfo, issue #156).
    System::Call 'kernel32::CreateFileW(w R9, i 0x20000, i 1, p 0, i 3, i 0x02200000, p 0) p .R8 ?e'
    Pop $0
    ${If} $R8 P= -1
      StrCpy $R8 0
      ${If} $0 = 2
      ${OrIf} $0 = 3
        StrCpy $R7 0
      ${Else}
        StrCpy $R7 3
      ${EndIf}
      Goto ${PREFIX}open_verified_directory_done
    ${EndIf}
    StrCpy $R7 1
    Call ${PREFIX}CheckProtectedObject
    ${If} $R7 <> 1
      System::Call 'kernel32::CloseHandle(p R8)'
      StrCpy $R8 0
    ${EndIf}
    ${PREFIX}open_verified_directory_done:
    Pop $1
    Pop $0
  FunctionEnd
!macroend

!macro OpenProtectedFile PREFIX
  Function ${PREFIX}OpenProtectedFile
    ; in:  $R9 = file path, $R7 = extra access bits (0, or DELETE 0x10000)
    ; out: $R8 = handle (0 when not opened), $R7 = 0 missing | 1 verified | 2/3 refusal
    Push $0
    Push $1
    StrCpy $R8 0
    StrCpy $0 0x80000000  ; GENERIC_READ
    IntOp $0 $0 | $R7
    ; OPEN_EXISTING with OPEN_REPARSE_POINT, share read only
    System::Call 'kernel32::CreateFileW(w R9, i r0, i 1, p 0, i 3, i 0x00200000, p 0) p .R8 ?e'
    Pop $1
    ${If} $R8 P= -1
      StrCpy $R8 0
      ${If} $1 = 2
      ${OrIf} $1 = 3
        StrCpy $R7 0
      ${Else}
        StrCpy $R7 3
      ${EndIf}
      Goto ${PREFIX}open_protected_file_done
    ${EndIf}
    StrCpy $R7 0
    Call ${PREFIX}CheckProtectedObject
    ${If} $R7 <> 1
      System::Call 'kernel32::CloseHandle(p R8)'
      StrCpy $R8 0
    ${EndIf}
    ${PREFIX}open_protected_file_done:
    Pop $1
    Pop $0
  FunctionEnd
!macroend

; ---------------------------------------------------------------------------
; Object checks: handle type, attributes, hard links, streams, owner, DACL.
; ---------------------------------------------------------------------------

!macro CheckProtectedObject PREFIX
  Function ${PREFIX}CheckProtectedObject
    ; in:  $R8 = open handle, $R9 = path, $R7 = 1 directory | 0 file
    ; out: $R7 = 1 verified; any other value refuses, coded by stage:
    ; 2 dir attrs, 4 file attrs/links, 6 file type, 8/10/14 streams,
    ; 16 owner/DACL unacceptable, 18 owner/DACL internal failure
    Push $0
    Push $1
    Push $2
    Push $3
    Push $4
    Push $5
    Push $R6
    StrCpy $5 $R7
    StrCpy $R7 3
    ; BY_HANDLE_FILE_INFORMATION: attributes, then size high/low and links.
    System::Alloc 52
    Pop $0
    ${If} $0 = 0
      Goto ${PREFIX}check_object_done
    ${EndIf}
    System::Call 'kernel32::GetFileInformationByHandle(p R8, p r0) i .r1'
    ${If} $1 = 0
      System::Free $0
      Goto ${PREFIX}check_object_done
    ${EndIf}
    System::Call '*$0(i .r1, &v28, i .r2, i .r3, i .r4)'
    System::Free $0
    ; The attribute mask belongs on the attributes dword (r1); masking the
    ; size-high dword rejected every directory.
    IntOp $1 $1 & 0x450  ; DIRECTORY | DEVICE | REPARSE_POINT
    ${If} $5 = 1
      ${If} $1 <> 0x10
        StrCpy $R7 2
        Goto ${PREFIX}check_object_done
      ${EndIf}
    ${Else}
      ${If} $1 <> 0
      ${OrIf} $4 <> 1
        StrCpy $R7 4
        Goto ${PREFIX}check_object_done
      ${EndIf}
    ${EndIf}
    ; Only real disk objects; pipes, character devices and the like are refused.
    System::Call 'kernel32::GetFileType(p R8) i .r1'
    ${If} $1 <> 1
      StrCpy $R7 6
      Goto ${PREFIX}check_object_done
    ${EndIf}
    ; Streams. Only the documented no-stream/end results are benign.
    ; WIN32_FIND_STREAM_DATA: 8-byte LARGE_INTEGER + WCHAR[296] = 600 bytes.
    System::Alloc 600
    Pop $0
    ${If} $0 = 0
      Goto ${PREFIX}check_object_done
    ${EndIf}
    System::Call 'kernel32::FindFirstStreamW(w R9, i 0, p r0, i 0) p .r1 ?e'
    Pop $2
    ${If} $1 P= -1
      ${If} $2 <> 38
        System::Free $0
        Goto ${PREFIX}check_object_done
      ${EndIf}
      ${If} $5 = 1
        ; a directory with no streams is fine
      ${Else}
        ; a disk file always carries ::$DATA; no stream is ambiguous
        System::Free $0
        StrCpy $R7 8
        Goto ${PREFIX}check_object_done
      ${EndIf}
    ${Else}
      ${If} $5 = 1
        ; any stream on a directory is a refusal
        System::Call 'kernel32::FindClose(p r1)'
        System::Free $0
        StrCpy $R7 10
        Goto ${PREFIX}check_object_done
      ${EndIf}
      ; The first stream of a disk file is ::$DATA by NTFS contract, and
      ; the digest check pins its bytes; parsing the WIN32_FIND_STREAM_DATA
      ; name field from NSIS has proven fragile. The meaningful property is
      ; that no SECOND stream exists, which is checked directly below.
      System::Call 'kernel32::FindNextStreamW(p r1, p r0) i .r4 ?e'
      Pop $5
      System::Call 'kernel32::FindClose(p r1)'
      ${If} $4 <> 0
      ${OrIf} $5 <> 38
        System::Free $0
        StrCpy $R7 14
        Goto ${PREFIX}check_object_done
      ${EndIf}
    ${EndIf}
    System::Free $0
    ; The owner/DACL proof (issue #156): a protected destination must be
    ; owned by SYSTEM, Administrators or TrustedInstaller, and its DACL
    ; must grant write-capable access only to that same trust set. The
    ; verdict maps onto the refusal-code series: 16 = owner/DACL
    ; unacceptable, 18 = internal API failure.
    StrCpy $R7 0
    Call ${PREFIX}CheckProtectedAcl
    ${If} $R7 = 2
      StrCpy $R7 16
    ${ElseIf} $R7 <> 1
      StrCpy $R7 18
    ${EndIf}
    ${PREFIX}check_object_done:
    Pop $R6
    Pop $5
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd
!macroend

!macro SidIsTrusted SIDSTR TRUSTEEVAR FLAGVAR
  Push $R0
  Push $R1
  Push $R2
  ; The converted SID pointer lands in an explicit 4-byte buffer. The
  ; plugin's implicit *p destination form is pointer-sized only, and the
  ; ACL layer no longer relies on it (the 1.3.1 heap-corruption class,
  ; issue #156). Only $R0-$R2 are touched, and they are saved/restored, so
  ; the caller's registers - including its trustee pointer - survive.
  System::Alloc 4
  Pop $R0
  ${If} $R0 P<> 0
    System::Call 'kernel32::RtlZeroMemory(p R0, i 4)'
    System::Call 'advapi32::ConvertStringSidToSidW(w "${SIDSTR}", p R0) i .R1'
    ${If} $R1 <> 0
      System::Call '*$R0(i .R2)'
      System::Call 'advapi32::EqualSid(p ${TRUSTEEVAR}, p R2) i .R1'
      ${If} $R1 <> 0
        StrCpy ${FLAGVAR} 1
      ${EndIf}
      System::Call 'kernel32::LocalFree(p R2)'
    ${EndIf}
    System::Free $R0
  ${EndIf}
  Pop $R2
  Pop $R1
  Pop $R0
!macroend

; Append one diagnostic line to the shared refusal log without aborting.
; Silent runs (CI, management tools) print that log on failure, so every
; ACL refusal path names its exact stage.
!macro AclRefuseDetail TEXT
  Push $0
  FileOpen $0 "$TEMP\UseOrLose-setup-refusal.txt" a
  FileWrite $0 "${TEXT}$\r$\n"
  FileClose $0
  Pop $0
!macroend

; Diagnostic detail for the owner path: convert the untrusted owner SID to
; its string form and append it to the refusal log. Explicit buffers and
; the bounded WCHAR array read only; runs solely on the refusal path.
!macro AclRefuseOwnerDetail SIDVAR
  Push $R0
  Push $R1
  Push $R2
  System::Alloc 4
  Pop $R0
  ${If} $R0 P<> 0
    System::Call 'kernel32::RtlZeroMemory(p R0, i 4)'
    System::Call 'advapi32::ConvertSidToStringSidW(p ${SIDVAR}, p R0) i .R1'
    ${If} $R1 <> 0
      System::Call '*$R0(p .R2)'
      System::Call '*$R2(&w256 .R1)'
      Push $0
      FileOpen $0 "$TEMP\UseOrLose-setup-refusal.txt" a
      FileWrite $0 "ACL proof refused (owner $R1)$\r$\n"
      FileClose $0
      Pop $0
      System::Call 'kernel32::LocalFree(p R2)'
    ${EndIf}
    System::Free $R0
  ${EndIf}
  Pop $R2
  Pop $R1
  Pop $R0
!macroend

!macro CheckProtectedAcl PREFIX
  Function ${PREFIX}CheckProtectedAcl
    ; in:  $R8 = open handle (held by the caller of ${PREFIX}CheckProtectedObject)
    ; out: $R7 = 1 acceptable | 2 unacceptable | 3 internal failure
    ; Only $0-$9 are used internally, so the caller's R registers - most
    ; importantly $R5/$R6, which carry the staged uninstaller size/digest -
    ; survive intact. Every System::Call in this function uses explicit
    ; buffers; the implicit *p/*i destination forms that mis-sized buffers
    ; and corrupted the heap in the 1.3.1 disabled layer are gone
    ; (issue #156).
    Push $0
    Push $1
    Push $2
    Push $3
    Push $4
    Push $5
    Push $6
    Push $7
    Push $8
    Push $9
    StrCpy $R7 3
    ; SE_FILE_OBJECT (1) with OWNER | GROUP | DACL (7) security information.
    ; Four explicit 4-byte buffers receive the owner, group, DACL and
    ; descriptor pointers.
    System::Alloc 4
    Pop $0
    System::Alloc 4
    Pop $1
    System::Alloc 4
    Pop $2
    System::Alloc 4
    Pop $3
    ${If} $0 = 0
    ${OrIf} $1 = 0
    ${OrIf} $2 = 0
    ${OrIf} $3 = 0
      Goto ${PREFIX}check_acl_free_buffers
    ${EndIf}
    System::Call 'kernel32::RtlZeroMemory(p r0, i 4)'
    System::Call 'kernel32::RtlZeroMemory(p r1, i 4)'
    System::Call 'kernel32::RtlZeroMemory(p r2, i 4)'
    System::Call 'kernel32::RtlZeroMemory(p r3, i 4)'
    System::Call 'advapi32::GetSecurityInfo(p R8, i 1, i 7, p r0, p r1, p r2, p 0, p r3) i .r4'
    ${If} $4 <> 0
      !insertmacro AclRefuseDetail "ACL proof failed (security-info error $4)"
      Goto ${PREFIX}check_acl_free_buffers
    ${EndIf}
    ; Read each returned pointer out of its buffer.
    System::Call '*$0(i .r4)'   ; $4 = owner SID
    System::Call '*$1(i .r5)'   ; $5 = group SID
    System::Call '*$2(i .r6)'   ; $6 = DACL
    System::Call '*$3(i .r7)'   ; $7 = security descriptor (LocalFree at exit)
    StrCpy $R7 2
    ; A NULL DACL grants everything to everyone.
    ${If} $6 P= 0
      !insertmacro AclRefuseDetail "ACL proof refused (null dacl)"
      Goto ${PREFIX}check_acl_free_buffers_sd
    ${EndIf}
    ; The owner must be SYSTEM, Administrators or TrustedInstaller. The
    ; owner pointer stays in $4 while SidIsTrusted runs: that macro only
    ; ever touches $R0-$R2, which it saves and restores itself.
    StrCpy $8 0
    !insertmacro SidIsTrusted "S-1-5-18" r4 $8
    !insertmacro SidIsTrusted "S-1-5-32-544" r4 $8
    !insertmacro SidIsTrusted "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464" r4 $8
    ${If} $8 = 0
      !insertmacro AclRefuseOwnerDetail r4
      Goto ${PREFIX}check_acl_free_buffers_sd
    ${EndIf}
    ; Materialize the ACL as explicit entries. The count and list-pointer
    ; buffers re-zero the GetSecurityInfo buffers $0/$1 (still allocated).
    System::Call 'kernel32::RtlZeroMemory(p r0, i 4)'
    System::Call 'kernel32::RtlZeroMemory(p r1, i 4)'
    System::Call 'advapi32::GetExplicitEntriesFromAclW(p r6, p r0, p r1) i .r4'
    ${If} $4 <> 0
      !insertmacro AclRefuseDetail "ACL proof failed (entries error $4)"
      StrCpy $R7 3
      Goto ${PREFIX}check_acl_free_buffers_sd
    ${EndIf}
    System::Call '*$0(i .r4)'   ; $4 = entry count
    System::Call '*$1(i .r5)'   ; $5 = entry list base
    ; The GetSecurityInfo out-pointer holder buffers are all consumed now
    ; (DACL lives in $6, descriptor in $7), so free all four here: the
    ; entry loop below reuses $2/$3 as member targets, and a later free
    ; would release an ACE value instead of a buffer address (review F1).
    System::Free $0
    System::Free $1
    System::Free $2
    System::Free $3
    ; Stash the list base, DACL and descriptor in a scratch block so every
    ; register can serve as a member target in the entry loop below.
    System::Alloc 12
    Pop $8
    ${If} $8 = 0
      StrCpy $R7 3
      Goto ${PREFIX}check_acl_free_list_sd
    ${EndIf}
    System::Call '*$8(i r5, i r6, i r7)'
    IntOp $0 $4 * 32
    IntOp $0 $0 + $5      ; $0 = one past the last entry
    StrCpy $9 $5          ; $9 = current entry pointer
    ${PREFIX}check_acl_loop:
    ${If} $9 U>= $0
      ; A complete pass over every applicable entry: acceptable. The
      ; verdict is set here, not in the shared cleanup below, because $R7
      ; still carries the assume-unacceptable value 2 through the loop
      ; (issue #156: the first re-enablement incorrectly kept it).
      StrCpy $R7 1
      Goto ${PREFIX}check_acl_entries_done
    ${EndIf}
    ; EXPLICIT_ACCESS is 32 bytes on x86: permissions, mode, inheritance,
    ; then TRUSTEE (multiple-trustee pointer, operation, form, type, name).
    ; The members use the documented i/p forms with dot destinations and
    ; &v4 padding for the unused TrusteeType dword - no plain w member.
    System::Call '*$9(i .r1, i .r2, i .r3, p .r4, i .r5, i .r6, &v4, p .r7)'
    ${If} $2 = 1
      ; GRANT_ACCESS. A non-SID trustee form, a multiple trustee, or a
      ; nonzero multiple-trustee operation is unsupported: fail closed.
      ${If} $6 <> 0
      ${OrIf} $4 P<> 0
      ${OrIf} $5 <> 0
        Goto ${PREFIX}check_acl_refuse
      ${EndIf}
      ; Inherit-only ACEs do not grant on this object; the child objects
      ; are checked when they are themselves opened.
      IntOp $4 $3 & 8
      ${If} $4 <> 0
        Goto ${PREFIX}check_acl_next
      ${EndIf}
      StrCpy $4 0
      !insertmacro SidIsTrusted "S-1-5-18" r7 $4
      !insertmacro SidIsTrusted "S-1-5-32-544" r7 $4
      !insertmacro SidIsTrusted "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464" r7 $4
      ${If} $4 = 0
        ; An untrusted trustee may not hold any write-capable grant:
        ; generic ALL/WRITE or the mapped file/directory write bits.
        IntOp $4 $1 & 0x10000000
        ${If} $4 <> 0
          Goto ${PREFIX}check_acl_refuse
        ${EndIf}
        IntOp $4 $1 & 0x40000000
        ${If} $4 <> 0
          Goto ${PREFIX}check_acl_refuse
        ${EndIf}
        IntOp $4 $1 & 0xD0156
        ${If} $4 <> 0
          Goto ${PREFIX}check_acl_refuse
        ${EndIf}
      ${EndIf}
    ${ElseIf} $2 <> 3
      ; DENY_ACCESS (3) reduces access and is fine; any other mode fails
      ; closed.
      Goto ${PREFIX}check_acl_refuse
    ${EndIf}
    ${PREFIX}check_acl_next:
    IntOp $9 $9 + 32
    Goto ${PREFIX}check_acl_loop
    ${PREFIX}check_acl_refuse:
    StrCpy $R7 2
    !insertmacro AclRefuseDetail "ACL proof refused (mask $1, mode $2, form $6)"
    ${PREFIX}check_acl_entries_done:
    System::Call '*$8(i .r5, i .r6, i .r7)'
    System::Free $8
    System::Call 'kernel32::LocalFree(p r5)'
    Goto ${PREFIX}check_acl_free_sd
    ${PREFIX}check_acl_free_list_sd:
    System::Call 'kernel32::LocalFree(p r5)'
    ${PREFIX}check_acl_free_sd:
    System::Call 'kernel32::LocalFree(p r7)'
    Goto ${PREFIX}check_acl_done
    ${PREFIX}check_acl_free_buffers_sd:
    System::Free $0
    System::Free $1
    System::Free $2
    System::Free $3
    System::Call 'kernel32::LocalFree(p r7)'
    Goto ${PREFIX}check_acl_done
    ${PREFIX}check_acl_free_buffers:
    ${If} $0 P<> 0
      System::Free $0
    ${EndIf}
    ${If} $1 P<> 0
      System::Free $1
    ${EndIf}
    ${If} $2 P<> 0
      System::Free $2
    ${EndIf}
    ${If} $3 P<> 0
      System::Free $3
    ${EndIf}
    ${PREFIX}check_acl_done:
    Pop $9
    Pop $8
    Pop $7
    Pop $6
    Pop $5
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd
!macroend

; ---------------------------------------------------------------------------
; Streaming SHA-256 over an open handle (bcrypt), exact byte count.
; ---------------------------------------------------------------------------

!macro HashOpenFile PREFIX
  Function ${PREFIX}HashOpenFile
    ; in:  $R9 = open handle positioned at offset zero (callers copy R8 here; the function clears R8 as its output)
    ; out: $R8 = 64 lowercase hex characters, or "" on failure
    ;      $R7 = byte count (valid only when $R8 is non-empty)
    Push $0
    Push $1
    Push $2
    Push $3
    Push $4
    Push $5
    Push $6
    StrCpy $R8 ""
    StrCpy $R7 0
    System::Alloc 52
    Pop $0
    ${If} $0 = 0
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    System::Call 'kernel32::GetFileInformationByHandle(p R9, p r0) i .r1'
    ${If} $1 = 0
      System::Free $0
      StrCpy $R8 "hash-info"
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    System::Call '*$0(i .r1, &v28, i .r2, i .r3, i .r4)'
    System::Free $0
    IntOp $1 $1 & 0x450
    ${If} $1 <> 0
    ${OrIf} $2 <> 0
    ${OrIf} $4 <> 1
      StrCpy $R8 "hash-attr-$1-$2-$4"
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    StrCpy $R7 $3
    System::Call 'bcrypt::BCryptOpenAlgorithmProvider(*i .r0, w "SHA256", p 0, i 0) i .r1'
    ${If} $1 <> 0
      StrCpy $R8 "hash-open-alg-$1"
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    System::Call 'bcrypt::BCryptCreateHash(p r0, *i .r2, p 0, i 0, p 0, i 0, i 0) i .r1'
    ${If} $1 <> 0
      System::Call 'bcrypt::BCryptCloseAlgorithmProvider(p r0, i 0)'
      StrCpy $R8 "hash-create-$1"
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    System::Alloc 1048576
    Pop $3
    ${If} $3 = 0
      System::Call 'bcrypt::BCryptDestroyHash(p r2)'
      System::Call 'bcrypt::BCryptCloseAlgorithmProvider(p r0, i 0)'
      StrCpy $R8 "hash-alloc"
      Goto ${PREFIX}hash_open_file_done
    ${EndIf}
    StrCpy $4 0
    ${PREFIX}hash_open_file_read:
    System::Call 'kernel32::ReadFile(p R9, p r3, i 1048576, *i .r5, p 0) i .r1'
    ${If} $1 = 0
      StrCpy $R8 "hash-read"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    ${If} $5 = 0
      Goto ${PREFIX}hash_open_file_finish
    ${EndIf}
    System::Call 'bcrypt::BCryptHashData(p r2, p r3, i r5, i 0) i .r1'
    ${If} $1 <> 0
      StrCpy $R8 "hash-data-$1"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    IntOp $4 $4 + $5
    Goto ${PREFIX}hash_open_file_read
    ${PREFIX}hash_open_file_finish:
    ; Exact byte count, including the zero-byte case.
    ${If} $4 <> $R7
      StrCpy $R8 "hash-size-$4-$R7"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    System::Alloc 32
    Pop $5
    ${If} $5 = 0
      StrCpy $R8 "hash-finish-alloc"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    System::Call 'bcrypt::BCryptFinishHash(p r2, p r5, i 32, i 0) i .r1'
    ${If} $1 <> 0
      System::Free $5
      StrCpy $R8 "hash-finish-$1"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    ; CRYPT_STRING_HEXRAW | CRYPT_STRING_NOCRLF
    System::Call 'crypt32::CryptBinaryToStringW(p r5, i 32, i 0x4000000c, w .R8, *i 65) i .r1'
    System::Free $5
    ${If} $1 = 0
      StrCpy $R8 "hash-hex"
      Goto ${PREFIX}hash_open_file_fail
    ${EndIf}
    StrLen $1 $R8
    ${If} $1 <> 64
      StrCpy $R8 "hash-hex-len-$1"
    ${EndIf}
    ${PREFIX}hash_open_file_fail:
    System::Free $3
    System::Call 'bcrypt::BCryptDestroyHash(p r2)'
    System::Call 'bcrypt::BCryptCloseAlgorithmProvider(p r0, i 0)'
    ${PREFIX}hash_open_file_done:
    Pop $6
    Pop $5
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd
!macroend

; ---------------------------------------------------------------------------
; Strict registry reads and the product mutex.
; ---------------------------------------------------------------------------

!macro ReadProductValue PREFIX
  Function ${PREFIX}ReadProductValue
    ; in:  $R9 = value name
    ; out: $R8 = string value ("" when absent), $R7 = 0 present | 1 absent | 2 refused
    ; Only REG_SZ values of bounded size with a NUL terminator are accepted.
    Push $0
    Push $1
    Push $2
    Push $3
    Push $4
    Push $5
    Push $6
    StrCpy $R8 ""
    StrCpy $R7 2
    ; HKLM with KEY_QUERY_VALUE | KEY_WOW64_64KEY
    System::Call 'advapi32::RegOpenKeyExW(i 0x80000002, w "${PRODUCT_REG_KEY}", i 0, i 0x0101, *i .r0) i .r1'
    ${If} $1 <> 0
      ${If} $1 = 2
        StrCpy $R7 1
      ${EndIf}
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    System::Call 'advapi32::RegQueryValueExW(i r0, w R9, p 0, *i .r2, p 0, *i .r3) i .r1'
    ${If} $1 <> 0
      ${If} $1 = 2
        StrCpy $R7 1
      ${EndIf}
      System::Call 'advapi32::RegCloseKey(p r0)'
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    ${If} $2 <> 1
    ${OrIf} $3 > 8192
    ${OrIf} $3 < 2
      System::Call 'advapi32::RegCloseKey(p r0)'
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    System::Alloc $3
    Pop $4
    ${If} $4 = 0
      System::Call 'advapi32::RegCloseKey(p r0)'
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    System::Call 'kernel32::RtlZeroMemory(p r4, i r3)'
    ; The data fetch needs the buffer size as the INPUT of lpcbData (*i r3,
    ; not *i .r3: a dot source would pass an uninitialized zero size and
    ; RegQueryValueExW would refuse with ERROR_MORE_DATA).
    System::Call 'advapi32::RegQueryValueExW(i r0, w R9, p 0, *i .r2, p r4, *i r3) i .r1'
    ${If} $1 <> 0
    ${OrIf} $2 <> 1
      System::Free $4
      System::Call 'advapi32::RegCloseKey(p r0)'
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    ; REG_SZ must be NUL terminated within its reported byte count.
    IntOp $5 $4 + $3
    IntOp $5 $5 - 2
    System::Call '*$5(i .r6)'
    IntOp $6 $6 & 0xFFFF
    ${If} $6 <> 0
      System::Free $4
      System::Call 'advapi32::RegCloseKey(p r0)'
      Goto ${PREFIX}read_product_value_done
    ${EndIf}
    ; The REG_SZ was NUL-checked within its reported byte count above; read
    ; it with the bounded WCHAR array form (a plain w member has no position
    ; in a struct read and silently yields nothing).
    System::Call '*$4(&w${NSIS_MAX_STRLEN} .R8)'
    StrCpy $R7 0
    System::Free $4
    System::Call 'advapi32::RegCloseKey(p r0)'
    ${PREFIX}read_product_value_done:
    Pop $6
    Pop $5
    Pop $4
    Pop $3
    Pop $2
    Pop $1
    Pop $0
  FunctionEnd
!macroend

!macro AcquireProductMutex PREFIX
  Function ${PREFIX}AcquireProductMutex
    ; out: $R7 = 0 acquired | 1 held by another process | 2 internal failure
    ;      $R8 = mutex handle (valid when $R7 = 0)
    Push $0
    System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\UseOrLose-Installer") p .R8 ?e'
    Pop $0
    ${If} $R8 P= 0
      StrCpy $R7 2
    ${ElseIf} $0 = 183
      System::Call 'kernel32::CloseHandle(p R8)'
      StrCpy $R8 0
      StrCpy $R7 1
    ${Else}
      StrCpy $R7 0
    ${EndIf}
    Pop $0
  FunctionEnd
!macroend
