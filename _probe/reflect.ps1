$ErrorActionPreference = 'Stop'
$dll = 'D:\Program Files (x86)\Steam\steamapps\common\Cell to Singularity\CellToSingularity_Data\Managed\Assembly-CSharp.dll'
$dir = Split-Path -LiteralPath $dll
$onResolve = [System.ResolveEventHandler]{
  param($sender, $e)
  try {
    $name = New-Object System.Reflection.AssemblyName($e.Name)
    $path = Join-Path $dir ($name.Name + '.dll')
    if (Test-Path -LiteralPath $path) { return [System.Reflection.Assembly]::ReflectionOnlyLoadFrom($path) }
  } catch {}
  return $null
}
[AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve($onResolve)
$asm = [System.Reflection.Assembly]::ReflectionOnlyLoadFrom($dll)
try { $types = $asm.GetTypes() } catch [System.Reflection.ReflectionTypeLoadException] { $types = $_.Exception.Types | Where-Object { $_ } }
Write-Output ("TYPES: {0}" -f $types.Count)
$BF = [System.Reflection.BindingFlags]'Public,NonPublic,Static,Instance,DeclaredOnly'

Write-Output "=== FIELDS matching logit ==="
foreach ($t in $types) {
  try { $fields = $t.GetFields($BF) } catch { continue }
  foreach ($f in $fields) {
    if ($f.Name -match '(?i)logit') {
      Write-Output ("{0} :: {1} {2} (static={3})" -f $t.FullName, $f.FieldType.FullName, $f.Name, $f.IsStatic)
    }
  }
}

Write-Output "=== METHODS matching logit ==="
foreach ($t in $types) {
  try { $methods = $t.GetMethods($BF) } catch { continue }
  foreach ($m in $methods) {
    if ($m.Name -match '(?i)logit') {
      $ps = ($m.GetParameters() | ForEach-Object { $_.ParameterType.Name + ' ' + $_.Name }) -join ', '
      Write-Output ("{0} :: {1} {2}({3}) static={4}" -f $t.FullName, $m.ReturnType.Name, $m.Name, $ps, $m.IsStatic)
    }
  }
}

Write-Output "=== PROPERTIES matching logit ==="
foreach ($t in $types) {
  try { $props = $t.GetProperties($BF) } catch { continue }
  foreach ($p in $props) {
    if ($p.Name -match '(?i)logit') {
      Write-Output ("{0} :: {1} {2} static={3}" -f $t.FullName, $p.PropertyType.FullName, $p.Name, ($p.GetGetMethod($true) -and $p.GetGetMethod($true).IsStatic))
    }
  }
}
