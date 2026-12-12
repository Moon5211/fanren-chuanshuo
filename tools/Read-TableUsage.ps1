#Requires -Version 7.3
param([Parameter(Mandatory=$true)][string]$Game, [Parameter(Mandatory=$true)][string]$ReportPath)
if (Test-Path -LiteralPath $ReportPath) {throw "Choose an unused report file"}
# Read only the managed metadata and named references. No assembly is loaded or executed.
$ErrorActionPreference='Stop'
$stream=[IO.File]::OpenRead((Resolve-Path -LiteralPath $Game))
$pe=[System.Reflection.PortableExecutable.PEReader]::new($stream)
try {
  $md=[System.Reflection.Metadata.PEReaderExtensions]::GetMetadataReader($pe)
  $token=[System.Reflection.Metadata.Ecma335.MetadataTokens]
  $labels=@{}
  $keep=@{}
  $fields=@{}
  foreach($tH in $md.TypeDefinitions){
    $t=$md.GetTypeDefinition($tH)
    $owner=$md.GetString($t.Name)
    $wanted=($owner -match '^Table[A-Za-z]' )
    if ($wanted){$fields[$owner]=@()}
    foreach($fh in $t.GetFields()){
      $i=$token::GetToken([System.Reflection.Metadata.EntityHandle]$fh)
      $field=$md.GetString($md.GetFieldDefinition($fh).Name)
      $labels[$i]="$owner.$field"
      if($wanted){
        $fields[$owner]+=$field
        $keep[$i]=$true
      }
    }
    foreach($mh in $t.GetMethods()){
      $i=$token::GetToken([System.Reflection.Metadata.EntityHandle]$mh)
      $labels[$i]="$owner."+$md.GetString($md.GetMethodDefinition($mh).Name)
    }
  }
  $ops=@{}
  foreach($f in [Reflection.Emit.OpCodes].GetFields()){
    $op=$f.GetValue($null); $ops[([int]$op.Value -band 65535)]=$op
  }
  $lens=@{InlineNone=0;ShortInlineI=1;ShortInlineBrTarget=1;ShortInlineVar=1;InlineVar=2;InlineI8=8;InlineR=8}
  $report=[Collections.Generic.List[object]]::new()
  $prefilter=[Collections.Generic.HashSet[int]]::new()
  foreach($i in $keep.Keys){[void]$prefilter.Add([int]$i)}
  $visited=0
  foreach($h in $md.MethodDefinitions){
    $m=$md.GetMethodDefinition($h)
    if(!$m.RelativeVirtualAddress){continue}
    $visited++
    $key=$token::GetToken([System.Reflection.Metadata.EntityHandle]$h)
    $name=$labels[$key]
    $bytes=[System.Reflection.Metadata.PEReaderExtensions]::GetMethodBody($pe,$m.RelativeVirtualAddress).GetILBytes()
    $active=$false
    # Preselect possible FieldDef references, then walk full instructions.
    if($bytes.Length){
      $p=[Array]::IndexOf($bytes,[byte]4)
      while($p -ge 0){
        if($p -ge 4 -and $bytes[$p-4] -ge 123 -and $bytes[$p-4] -le 128 -and $prefilter.Contains([BitConverter]::ToInt32($bytes,$p-3))){$active=$true;break}
        $p=[Array]::IndexOf($bytes,[byte]4,($p+1))
      }
    }
    if(!$active){continue}
    $reads=@{}
    for($p=0;$p -lt $bytes.Length;){
      $k=[int]$bytes[$p++]
      if($k -eq 254){$k=65024+[int]$bytes[$p++]}
      $o=$ops[$k]
      if ($null -eq $o){throw "Unknown opcode $k in $name"}
      $a=$o.OperandType.ToString()
      $size=4
      if($lens.ContainsKey($a)){$size=$lens[$a]}
      elseif($a -eq 'InlineSwitch'){$size=4+4*[BitConverter]::ToInt32($bytes,$p)}
      if($a -eq 'InlineField' -and $o.Name -in @('ldfld','ldsfld','ldflda','ldsflda')){
        $arg=[BitConverter]::ToInt32($bytes,$p)
        if($keep[$arg]){$reads[$labels[$arg]]=1}
      }
      $p+=$size
    }
    if($p -ne $bytes.Length){throw "Bad size $name"}
    if($reads.Count){$report.Add([ordered]@{method=$name;reads=@($reads.Keys|Sort-Object)})}
  }
  $out=[ordered]@{sha256=(Get-FileHash -LiteralPath $Game).Hash;typeCount=$md.TypeDefinitions.Count;methodCount=$md.MethodDefinitions.Count;bodiesVisited=$visited;fields=$fields;methods=$report}
  $out | ConvertTo-Json -Depth 8 -Compress | Set-Content -LiteralPath $ReportPath -Encoding utf8NoBOM
  "Scanned $visited bodies, selected $($report.Count)"
} finally {$pe.Dispose();$stream.Dispose()}
