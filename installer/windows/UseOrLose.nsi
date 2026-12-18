; Use or Lose Windows installer.
; Compile-time VERSION, NUMERIC_VERSION, SOURCE_DIR, OUTPUT_DIR, and PAYLOAD_INCLUDE
; are supplied by installer/package.py and the distribution workflow.
;
; I140-W: a destination that exists but is unregistered is adopted only when
; every surviving member independently matches this build's exact file list,
; sizes, and SHA-256 digests. Verified files stay in place; only missing
; files are published (never overwritten); the ownership record is committed
; last. Foreign, altered, or unverifiable content is refused without
; changing the folder. See PayloadIdentity.nsh and installer/package.py.

Unicode true
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "StrFunc.nsh"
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

; These checks complement package.py's pyproject-driven full validation and
; make a direct NSIS invocation fail clearly for the core applications.
!if ! /FileExists "${SOURCE_DIR}\use-or-lose.exe"
  !error "Required use-or-lose CLI is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\use-or-lose-mcp.exe"
  !error "Required Use or Lose MCP executable is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\UseOrLoseCalendar.exe"
  !error "Required Use or Lose Calendar executable is missing from SOURCE_DIR"
!endif
!if ! /FileExists "${SOURCE_DIR}\UseOrLoseAnalytics.exe"
  !error "Required Use or Lose Analytics executable is missing from SOURCE_DIR"
!endif

!define PRODUCT_NAME "Use or Lose"
!define PRODUCT_PUBLISHER "Joshua Guthrie"
!define PRODUCT_URL "https://www.westmouthbay.com/UseOrLose-application/"
!define PRODUCT_REG_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Use or Lose"
; Only uninstallers with this marker verify the full shortcut identity and
; the v4 verified-handle payload removal. The marker is committed last.
!define OWNERSHIP "UseOrLose-exact-payload-v4"
!define MUI_ABORTWARNING
!define MUI_ICON "..\..\assets\use-or-lose-icon.ico"
!define MUI_UNICON "..\..\assets\use-or-lose-icon.ico"

Name "${PRODUCT_NAME} ${VERSION}"
OutFile "${OUTPUT_DIR}\UseOrLose-Setup-${VERSION}-Windows-x64.exe"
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
  ; DACL-only descriptor: SYSTEM and Administrators full control, Users
  ; read and execute, protected (P) so nothing inherited sneaks in. The
  ; owner and group are NOT specified here - setting an owner at creation
  ; requires rights the caller may not hold on Program Files; the owner is
  ; set on the freshly created object below, where the creator always
  ; holds WRITE_OWNER.
  System::Call 'advapi32::ConvertStringSecurityDescriptorToSecurityDescriptorW(w "D:P(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)", i 1, *p .R4, *i 0) i .R7'
  ${If} $R7 <> 0
    !insertmacro Refuse "Setup could not prepare a private staging folder. No files were changed."
  ${EndIf}
  System::Alloc 12
  Pop $R1
  System::Call '*$R1(i 12, p R4, i 0)'
  System::Call 'kernel32::CreateDirectoryW(w r0, p R1) i .R7 ?e'
  Pop $R3
  System::Free $R1
  System::Call 'kernel32::LocalFree(p R4)'
  ${If} $R7 = 0
    ${If} $R3 = 183
      Goto stage_name_attempt
    ${EndIf}
    !insertmacro Refuse "Setup could not prepare a private staging folder (error $R3). No files were changed."
  ${EndIf}
  ; The stage root must present the protected-object proof (owner
  ; Administrators, DACL as above). A creator may always assign the owner
  ; of its own new object, so set it now that the directory exists.
  System::Call 'advapi32::CreateWellKnownSid(i 26, p 0, *p .R6, *i .R5) i .R7'
  ${If} $R7 <> 0
    !insertmacro Refuse "Setup could not prepare a private staging folder. No files were changed."
  ${EndIf}
  System::Call 'advapi32::SetNamedSecurityInfoW(w r0, i 1, i 1, p R6, p 0, p 0, p 0) i .R7'
  System::Call 'advapi32::LocalFree(p R6)'
  ${If} $R7 <> 0
    !insertmacro Refuse "Setup could not prepare a private staging folder (owner $R7). No files were changed."
  ${EndIf}
  StrCpy $R9 $0
  Call OpenVerifiedDirectory
  ${If} $R7 <> 1
    !insertmacro Refuse "Setup could not verify its private staging folder. No files were changed."
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p R8)'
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
    !insertmacro Refuse "Could not verify the Use or Lose uninstaller."
  ${EndIf}
  Push $R8
  StrCpy $R9 $R8
  Call HashOpenFile
  Pop $R3
  ${If} $R8 == ""
    System::Call 'kernel32::CloseHandle(p R3)'
    !insertmacro Refuse "Could not verify the Use or Lose uninstaller."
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
    !insertmacro Refuse "Setup cannot read the existing Use or Lose registration. No files were changed."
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
    ; retain the verified bytes, publish only what is missing.
    !insertmacro VerifyRecoveryTree
    !insertmacro PublishPayload $0
    !insertmacro PublishUninstaller "$0\Uninstall.exe"
    !insertmacro ReleaseRecoveryHandles
    !insertmacro VerifyRecoveryTree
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
    ${OrIf} $R7 <> 0
      System::Call 'kernel32::CloseHandle(p r5)'
      !insertmacro Refuse "Could not remove the previous Use or Lose payload. Close the application and retry."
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
    !insertmacro VerifyRecoveryTree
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
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "DisplayIcon" "$INSTDIR\UseOrLoseCalendar.exe"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${PRODUCT_REG_KEY}" "NoRepair" 1
  !insertmacro I140TestPause "before-ownership"
  WriteRegStr HKLM "${PRODUCT_REG_KEY}" "Ownership" "${OWNERSHIP}"
  ${If} ${Errors}
    !insertmacro Refuse "Could not record the Use or Lose installation."
  ${EndIf}

  ; 7. Shortcuts only after the ownership commit, as before.
  CreateDirectory "$SMPROGRAMS\Use or Lose"
  !insertmacro InstallShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Calendar.lnk" "UseOrLoseCalendar.exe" "StartMenuCalendar"
  !insertmacro InstallShortcut "$SMPROGRAMS\Use or Lose\Use or Lose Analytics.lnk" "UseOrLoseAnalytics.exe" "StartMenuAnalytics"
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
  !insertmacro CheckDirectory "" "$DESKTOP"
  !insertmacro InstallShortcut "$DESKTOP\Use or Lose Calendar.lnk" "UseOrLoseCalendar.exe" "DesktopCalendar"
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
  ${UnStrStr} $R8 "/UPGRADE" $CMDLINE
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
  ${UnStrStr} $R8 "/UPGRADE" $CMDLINE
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
  ${UnStrStr} $R8 "/UPGRADE" $CMDLINE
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
!insertmacro HashOpenFile ""
!insertmacro ReadProductValue ""
!insertmacro AcquireProductMutex ""
!insertmacro OpenProtectedFile "un."
!insertmacro CheckProtectedObject "un."
!insertmacro CheckProtectedAcl "un."
!insertmacro HashOpenFile "un."
!insertmacro ReadProductValue "un."
!insertmacro AcquireProductMutex "un."
