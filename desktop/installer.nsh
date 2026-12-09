!include "nsDialogs.nsh"
!include "LogicLib.nsh"

; Installer-only state must not be declared while electron-builder compiles
; the uninstaller (BUILD_UNINSTALLER). NSIS warns about unused variables and
; electron-builder treats those warnings as fatal.
!ifndef BUILD_UNINSTALLER
  Var ClinicRuntimeDialog
  Var ClinicRole
  Var ClinicHostRadio
  Var ClinicClientRadio
  Var ClinicNameInput
  Var ClinicDoctorInput
  Var ClinicAddressInput
  Var ClinicPhoneInput
  Var ClinicApiInput
  Var ClinicTimezoneInput
  Var ClinicName
  Var ClinicDoctor
  Var ClinicAddress
  Var ClinicPhone
  Var ClinicApi
  Var ClinicTimezone
  Var ClinicUnsafeValue
  Var ClinicProvisioningResultFile
  Var ClinicProvisioningStatus
  Var ClinicProvisioningMessage
  Var ClinicProvisioningCommand
  Var ClinicProvisioningArguments
  Var ClinicProvisioningDots
!endif ; BUILD_UNINSTALLER

!macro customWelcomePage
  !insertmacro MUI_PAGE_WELCOME
  Page custom ClinicRuntimePageCreate ClinicRuntimePageLeave
!macroend

!ifndef BUILD_UNINSTALLER
  !include "StrFunc.nsh"
  ${StrStr}

Function ClinicRuntimePageCreate
  nsDialogs::Create 1018
  Pop $ClinicRuntimeDialog
  ${If} $ClinicRuntimeDialog == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 16u "روش استقرار را انتخاب کنید. Host پایگاه داده و API را اجرا می‌کند؛ Client به Host موجود متصل می‌شود."
  Pop $0
  ${NSD_CreateRadioButton} 0 20u 48% 14u "Host / نصب مستقل"
  Pop $ClinicHostRadio
  ${NSD_Check} $ClinicHostRadio
  ${NSD_CreateRadioButton} 52% 20u 48% 14u "Client / اتصال به Host"
  Pop $ClinicClientRadio

  ; Two-column layout keeps all controls inside the standard NSIS wizard page.
  ${NSD_CreateLabel} 0 43u 47% 12u "نام کلینیک (برای Host)"
  Pop $0
  ${NSD_CreateText} 0 55u 47% 13u "کلینیک دکتر سعادت"
  Pop $ClinicNameInput
  ${NSD_CreateLabel} 0 79u 47% 12u "نام پزشک مسئول (برای Host)"
  Pop $0
  ${NSD_CreateText} 0 91u 47% 13u "دکتر سعادت"
  Pop $ClinicDoctorInput
  ${NSD_CreateLabel} 0 115u 47% 12u "نشانی کلینیک (اختیاری)"
  Pop $0
  ${NSD_CreateText} 0 127u 47% 13u ""
  Pop $ClinicAddressInput

  ${NSD_CreateLabel} 52% 43u 48% 12u "تلفن کلینیک (اختیاری)"
  Pop $0
  ${NSD_CreateText} 52% 55u 48% 13u ""
  Pop $ClinicPhoneInput
  ${NSD_CreateLabel} 52% 79u 48% 12u "نشانی HTTPS سرور Host (برای Client)"
  Pop $0
  ${NSD_CreateText} 52% 91u 48% 13u "https://"
  Pop $ClinicApiInput
  ${NSD_CreateLabel} 52% 115u 48% 12u "منطقه زمانی (برای Host)"
  Pop $0
  ${NSD_CreateText} 52% 127u 48% 13u "Asia/Tehran"
  Pop $ClinicTimezoneInput

  nsDialogs::Show
FunctionEnd

Function ClinicRuntimePageLeave
  ${NSD_GetState} $ClinicHostRadio $0
  ${If} $0 == "1"
    StrCpy $ClinicRole "Host"
  ${Else}
    StrCpy $ClinicRole "Client"
  ${EndIf}

  ${NSD_GetText} $ClinicNameInput $ClinicName
  ${NSD_GetText} $ClinicDoctorInput $ClinicDoctor
  ${NSD_GetText} $ClinicAddressInput $ClinicAddress
  ${NSD_GetText} $ClinicPhoneInput $ClinicPhone
  ${NSD_GetText} $ClinicApiInput $ClinicApi
  ${NSD_GetText} $ClinicTimezoneInput $ClinicTimezone

  ${If} $ClinicRole == "Host"
    ${If} $ClinicName == ""
      MessageBox MB_ICONEXCLAMATION|MB_OK "نام کلینیک برای نصب Host الزامی است."
      Abort
    ${EndIf}
    ${If} $ClinicTimezone == ""
      MessageBox MB_ICONEXCLAMATION|MB_OK "منطقه زمانی برای نصب Host الزامی است."
      Abort
    ${EndIf}
  ${Else}
    ${If} $ClinicApi == ""
      MessageBox MB_ICONEXCLAMATION|MB_OK "نشانی HTTPS سرور Host برای نصب Client الزامی است."
      Abort
    ${EndIf}
    ${StrStr} $ClinicUnsafeValue $ClinicApi "$\""
    ${If} $ClinicUnsafeValue != ""
      MessageBox MB_ICONEXCLAMATION|MB_OK "نشانی سرور دارای نویسه غیرمجاز است."
      Abort
    ${EndIf}
    ${StrStr} $ClinicUnsafeValue $ClinicApi "\"
    ${If} $ClinicUnsafeValue != ""
      MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
      Abort
    ${EndIf}
  ${EndIf}

  ; Prevent quoted command-line argument injection. Unicode/Persian text is allowed.
  ${StrStr} $ClinicUnsafeValue $ClinicName "$\""
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "نام کلینیک دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicName "\"
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicDoctor "$\""
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "نام پزشک دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicDoctor "\"
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicAddress "$\""
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "نشانی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicAddress "\"
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicPhone "$\""
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "تلفن دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicPhone "\"
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicTimezone "$\""
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "منطقه زمانی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
  ${StrStr} $ClinicUnsafeValue $ClinicTimezone "\"
  ${If} $ClinicUnsafeValue != ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "مقدار ورودی دارای نویسه غیرمجاز است."
    Abort
  ${EndIf}
FunctionEnd

Function ClinicProvisioningPageCreate
  nsDialogs::Create 1018
  Pop $ClinicRuntimeDialog
  ${If} $ClinicRuntimeDialog == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 20u "در حال راه‌اندازی محیط کلینیک"
  Pop $ClinicProvisioningMessage
  ${NSD_CreateLabel} 0 28u 100% 34u "در حال نصب و پیکربندی Python، PostgreSQL، پایگاه داده و سرویس API هستیم. این مرحله ممکن است چند دقیقه طول بکشد. لطفاً پنجره را نبندید."
  Pop $0

  StrCpy $ClinicProvisioningDots 0
  GetDlgItem $0 $HWNDPARENT 1
  EnableWindow $0 0
  GetDlgItem $0 $HWNDPARENT 2
  EnableWindow $0 0

  ${NSD_CreateTimer} ClinicProvisioningPoll 1000
  nsDialogs::Show
FunctionEnd

Function ClinicProvisioningPoll
  IfFileExists "$ClinicProvisioningResultFile" ClinicProvisioningReadResult ClinicProvisioningShowProgress

  ClinicProvisioningReadResult:
    FileOpen $0 "$ClinicProvisioningResultFile" r
    IfErrors ClinicProvisioningShowProgress
    FileRead $0 $ClinicProvisioningStatus
    FileClose $0
    StrCpy $ClinicProvisioningStatus $ClinicProvisioningStatus 1
    ${NSD_KillTimer} ClinicProvisioningPoll
    GetDlgItem $0 $HWNDPARENT 1
    EnableWindow $0 1
    GetDlgItem $0 $HWNDPARENT 2
    EnableWindow $0 1
    ${If} $ClinicProvisioningStatus == "0"
      ${NSD_SetText} $ClinicProvisioningMessage "راه‌اندازی محیط کلینیک با موفقیت انجام شد."
    ${Else}
      ${NSD_SetText} $ClinicProvisioningMessage "راه‌اندازی کامل نشد. گزارش خطا در مسیر C:\ProgramData\SaadatClinic\logs\installer-latest.log ذخیره شده است."
    ${EndIf}
    Return

  ClinicProvisioningShowProgress:
    IntOp $ClinicProvisioningDots $ClinicProvisioningDots + 1
    ${If} $ClinicProvisioningDots > 3
      StrCpy $ClinicProvisioningDots 1
    ${EndIf}
    ${If} $ClinicProvisioningDots == 1
      ${NSD_SetText} $ClinicProvisioningMessage "در حال نصب و پیکربندی اجزای کلینیک."
    ${ElseIf} $ClinicProvisioningDots == 2
      ${NSD_SetText} $ClinicProvisioningMessage "در حال نصب و پیکربندی اجزای کلینیک.."
    ${Else}
      ${NSD_SetText} $ClinicProvisioningMessage "در حال نصب و پیکربندی اجزای کلینیک..."
    ${EndIf}
FunctionEnd

Function ClinicProvisioningPageLeave
  ${NSD_KillTimer} ClinicProvisioningPoll
  ${If} $ClinicProvisioningStatus != "0"
    MessageBox MB_ICONSTOP|MB_OK "نصب محیط کلینیک ناموفق بود. گزارش کامل: C:\ProgramData\SaadatClinic\logs\installer-latest.log"
    SetErrorLevel 1
    Quit
  ${EndIf}
FunctionEnd

!macro customFinishPage
  Page custom ClinicProvisioningPageCreate ClinicProvisioningPageLeave

  ; customFinishPage replaces electron-builder's default finish page.
  ; Restore its standard run-after-install option after provisioning succeeds.
  !ifndef HIDE_RUN_AFTER_FINISH
    Function ClinicStartApp
      ${if} ${isUpdated}
        StrCpy $1 "--updated"
      ${else}
        StrCpy $1 ""
      ${endif}
      ${StdUtils.ExecShellAsUser} $0 "$launchLink" "open" "$1"
    FunctionEnd

    !define MUI_FINISHPAGE_RUN
    !define MUI_FINISHPAGE_RUN_FUNCTION "ClinicStartApp"
  !endif

  !insertmacro MUI_PAGE_FINISH
!macroend
!endif ; BUILD_UNINSTALLER

!macro customInstall
  InitPluginsDir
  StrCpy $ClinicProvisioningResultFile "$PLUGINSDIR\clinic-runtime-result.txt"
  Delete "$ClinicProvisioningResultFile"
  StrCpy $ClinicProvisioningArguments "-InstallerScriptPath $\"$INSTDIR\resources\installer\Install-ClinicRuntime.ps1$\" -ResultFile $\"$ClinicProvisioningResultFile$\" -LogFile $\"$%ProgramData%\SaadatClinic\logs\installer-latest.log$\" -BundleRoot $\"$INSTDIR\resources\offline$\""

  ${If} ${isUpdated}
    StrCpy $ClinicProvisioningArguments "$ClinicProvisioningArguments -Role Auto"
  ${Else}
    ${If} $ClinicRole == "Host"
      StrCpy $ClinicProvisioningArguments "$ClinicProvisioningArguments -Role Host -ClinicName $\"$ClinicName$\" -ResponsibleDoctorName $\"$ClinicDoctor$\" -ClinicAddress $\"$ClinicAddress$\" -ClinicPhoneNumber $\"$ClinicPhone$\" -Timezone $\"$ClinicTimezone$\""
    ${Else}
      StrCpy $ClinicProvisioningArguments "$ClinicProvisioningArguments -Role Client -ApiBaseUrl $\"$ClinicApi$\""
    ${EndIf}
  ${EndIf}

  StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" 0 +2
  StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  StrCpy $ClinicProvisioningCommand "$\"$0$\" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File $\"$INSTDIR\resources\installer\Invoke-ClinicRuntimeInstaller.ps1$\" -InstallRoot $\"$PROGRAMFILES64\SaadatClinic$\" $ClinicProvisioningArguments"

  IfSilent ClinicProvisioningSilent ClinicProvisioningInteractive

  ClinicProvisioningSilent:
    ExecWait $ClinicProvisioningCommand $0
    ${If} $0 != "0"
      MessageBox MB_ICONSTOP|MB_OK "پیکربندی سرویس‌های مدیریت مطب موفق نبود. گزارش کامل: C:\ProgramData\SaadatClinic\logs\installer-latest.log"
      Abort
    ${EndIf}
    StrCpy $ClinicProvisioningStatus "0"
    Goto ClinicProvisioningLaunchComplete

  ClinicProvisioningInteractive:
    ClearErrors
    Exec $ClinicProvisioningCommand
    ${If} ${Errors}
      MessageBox MB_ICONSTOP|MB_OK "اجرای فرآیند راه‌اندازی کلینیک ممکن نشد."
      Abort
    ${EndIf}

  ClinicProvisioningLaunchComplete:
!macroend

!macro customUnInstall
  StrCpy $0 "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" 0 +2
  StrCpy $0 "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  nsExec::ExecToLog '"$0" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\resources\installer\Remove-ClinicRuntime.ps1" -InstallRoot "$PROGRAMFILES64\SaadatClinic" -DataRoot "$%ProgramData%\SaadatClinic" -PythonInstallerPath "$INSTDIR\resources\offline\python-3.14.10-amd64.exe"'
  Pop $0
  ${If} $0 != "0"
    MessageBox MB_ICONSTOP|MB_OK "توقف سرویس‌ها یا حذف برنامه کامل نشد. برای جلوگیری از حذف ناقص، حذف نصب متوقف شد."
    Abort
  ${EndIf}
!macroend
