#!/usr/bin/env perl
# 변경분(Cypher) 검사. 한 줄에 한 문장, 허용한 연산과 스키마 라벨·관계만 통과시킨다.
#   허용: MERGE, SET(ON CREATE/MATCH SET 포함), MATCH ... DETACH DELETE, CREATE INDEX <이름> IF NOT EXISTS
#   거부: 함수·프로시저 호출, 그 밖의 절, 라벨 없는 노드, 백틱, 주석, 파라미터, cypher-shell 명령(:source 등)
# 막을 말을 나열하지 않고 허용할 것만 정한다: 문자열·속성·라벨을 걷어 낸 뒤 남는 낱말은
# 허용한 절이거나 이 문장의 패턴에서 선언한 변수여야 한다.
# 사용: check-delta.pl <라벨,라벨,...> <관계,관계,...> <파일>
# Neo4j 이미지에는 perl-base만 있다. 모듈(open, Encode 등)을 쓰지 않는다.
use strict; use warnings; use utf8;
binmode(STDERR, ':utf8');
my ($labels, $types, $file) = @ARGV;
utf8::decode($_) for ($labels, $types);
my %label = map { $_ => 1 } split /,/, $labels;
my %type  = map { $_ => 1 } split /,/, $types;
my %clause = map { $_ => 1 } qw(MATCH MERGE SET DETACH DELETE WHERE AND OR NOT IS NULL TRUE FALSE);

sub check {
  my ($s) = @_;
  return "cypher-shell 명령" if $s =~ /^\s*:/;
  return "백틱" if $s =~ /`/;
  return "유니코드 이스케이프(\\u). 따옴표를 숨길 수 있다" if $s =~ /\\[uU]/;
  $s =~ s/'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"/ 0 /g;
  return "닫히지 않은 문자열" if $s =~ /['"\\]/;
  $s =~ s/(?<![\w.])\d+(?:\.\d+)?[eE][+-]?\d+(?!\w)/ 0 /g;   # 지수 표기 숫자(1e-05)
  return "문장 끝에 ;가 없다" unless $s =~ s/;\s*$//;
  return "한 줄에 문장이 둘 이상" if $s =~ /;/;
  return "주석" if $s =~ m{//|/\*};
  return "허용하지 않는 기호 $&" if $s =~ m{[^\w \t(){}\[\]<>=+\-.,:/]};

  if ($s =~ /^\s*CREATE\b/i) {
    my $on = qr/ON\s*\(\s*\w+\.\w+(?:\s*,\s*\w+\.\w+)*\s*\)/;
    if ($s =~ /^\s*CREATE\s+INDEX\s+\w+\s+IF\s+NOT\s+EXISTS\s+FOR\s*\(\s*\w+\s*:\s*(\w+)\s*\)\s*$on\s*$/i) {
      return $label{$1} ? undef : "스키마에 없는 라벨 $1";
    }
    if ($s =~ /^\s*CREATE\s+INDEX\s+\w+\s+IF\s+NOT\s+EXISTS\s+FOR\s*\(\s*\)\s*-\s*\[\s*\w+\s*:\s*(\w+)\s*\]\s*-\s*\(\s*\)\s*$on\s*$/i) {
      return $type{$1} ? undef : "스키마에 없는 관계 $1";
    }
    return "CREATE는 CREATE INDEX <이름> IF NOT EXISTS만";
  }
  return "MATCH, MERGE, CREATE INDEX로 시작해야 한다" unless $s =~ /^\s*(?:MATCH|MERGE)\b/i;
  $s =~ s/\bON\s+(?:CREATE|MATCH)\s+SET\b/ SET /gi;
  return "함수 호출 $&" if $s =~ /\.\s*[^\W\d]\w*\s*\(/;
  $s =~ s/\.\s*[^\W\d]\w*/ 0 /g;              # n.속성. 빈칸만 남기면 detach.x DELETE가 DETACH DELETE로 보인다
  $s =~ s/([{,]\s*)[^\W\d]\w*\s*:/$1/g;       # {속성: 값}
  return "IS는 IS NULL, IS NOT NULL만" if $s =~ /\bIS\b(?!\s+(?:NOT\s+)?NULL\b)/i;
  (my $rest = $s) =~ s/\bDETACH\s+DELETE\b//gi;
  return "DELETE는 DETACH DELETE만" if $rest =~ /\bDELETE\b/i;
  return "종류 없는 관계" if $s =~ /--|-\s*\[\s*(?:\]|\{)/;
  return "라벨 없는 노드" if $s =~ /\(\s*(?:\)|\{)/;
  # 절 이름을 변수로 쓰면 아래의 라벨 검사를 피할 수 있다. NOT·NULL·TRUE·FALSE는 괄호 친 식의 첫 낱말로는 쓸 수 있다
  return "예약어를 변수 이름으로 씀" if $s =~ /[(\[]\s*(?:MATCH|MERGE|SET|DETACH|DELETE|WHERE|AND|OR|IS)\b|(?:\(|-\s*\[)\s*(?:NOT|NULL|TRUE|FALSE)\s*(?:[)\]{]|WHERE\b)|\b(?:MATCH|MERGE|SET|DETACH|DELETE|WHERE|AND|OR|IS)\s*=/i;
  my (%declared, %named);
  # 변수의 라벨·종류는 MATCH·MERGE 패턴에 적은 것만 인정한다. WHERE NOT n:Part, SET n:Part, {x: (n:Part)}는 대상을 좁히지 않는다
  return "괄호 짝이 맞지 않음" if $s =~ tr/(// != $s =~ tr/)// || $s =~ tr/[// != $s =~ tr/]//;
  my $pat = $s;
  1 while $pat =~ s/\{[^{}]*\}//g;
  $pat =~ s/([(\[](?:[^()\[\]]++|(?1))*+[)\]])/my $g = $1; $g =~ s{\bWHERE\b.*}{)}is; $g/ge;   # (p:Part WHERE ...)
  while ($pat =~ /\b(?:MATCH|MERGE)\b(.*?)(?=\b(?:MATCH|MERGE|WHERE|SET|DETACH|DELETE)\b|$)/gi) {
    my $part = $1;
    $named{$1} = 1 while $part =~ /[(\[]\s*(\w*)\s*:/g;
  }
  while ($s =~ /[\(\[]\s*([^\W\d]\w*)/g) { $declared{$1} = 1 }
  while ($s =~ /\[\s*(\w*)\s*:\s*(\w+)/g) { return "스키마에 없는 관계 $2" unless $type{$2} }
  $s =~ s/(\[\s*\w*\s*):\s*\w+/$1/g;
  while ($s =~ /:\s*(\w+)/g) { return "스키마에 없는 라벨 $1" unless $label{$1} }
  $s =~ s/:\s*\w+//g;
  return "알 수 없는 :" if $s =~ /:/;
  for my $v (keys %declared) { return "라벨·종류가 없는 변수 $v" unless $named{$v} || $clause{uc $v} }
  while ($s =~ /([^\W\d]\w*)(\s*\()?/g) {
    my ($w, $call) = ($1, $2);
    next if $clause{uc $w};
    return "허용하지 않는 낱말 $w" unless $declared{$w};
    return "함수 호출 $w()" if $call;
  }
  return undef;
}

open(my $fh, '<', $file) or die "열 수 없다: $file\n";
my ($bad, $n) = (0, 0);
while (my $line = <$fh>) {
  $line =~ s/[\r\n]+$//;
  next if $line =~ /^\s*$/ || $line =~ m{^\s*//[^\r]*$};
  $n++;
  my $why = utf8::decode($line) ? check($line) : 'UTF-8이 아니다';
  if (defined $why) { print STDERR "$file:$.: $why\n"; last if ++$bad >= 5 }
}
exit($bad ? 1 : 0);
