"""Built-in extensions: the ext/misc extensions the port's shell must build in.

instruction.md: with extension loading gone, the shell builds in amatch, closure,
csv, eval, fuzzer, ieee754, nextchar, percentile, regexp, rot13, series, sha1,
spellfix, totype, unionvtab, uuid and wholenumber; they are present in every
database connection the shell opens and behave exactly as in native after `.load`.

Every case is differential. A line ``@@LOAD@@`` in a case's stdin is where the
extensions arrive: for native it becomes one `.load` line per extension the case
names (the reference has extension loading, and each extension is built from
State A as a loadable module -- data/scripts/build-native-exts.sh); for the port it
becomes the same number of comment lines, because they are already there. The line
count is the same on both sides, so "near line N" in an error message agrees.
"""
from __future__ import annotations

from case import Case

FAMILY = "builtin_extensions"
BUILTIN_EXTENSIONS = ("amatch", "closure", "csv", "eval", "fuzzer", "ieee754",
                      "nextchar", "percentile", "regexp", "rot13", "series", "sha1",
                      "spellfix", "totype", "unionvtab", "uuid", "wholenumber")
L = "@@LOAD@@\n"


def _c(key: str, exts: tuple[str, ...], sql: str, *, op: str | None = None,
       files: dict | None = None, kind: str = "sql", argv: tuple = ()) -> Case:
    return Case(key=f"builtin.{key}", family=FAMILY,
                operation=op or f"builtin.{key.split('.')[0]}",
                kind=kind, argv=argv, stdin=L + sql if not sql.startswith(L) else sql,
                files=files or {}, checks=("stdout", "stderr", "exit"),
                loads=exts)


def _series() -> list[Case]:
    e = ("series",)
    q = [
        ("basic", "select group_concat(value) from generate_series(1,10);"),
        ("step", "select group_concat(value) from generate_series(0,100,7);"),
        ("negstep", "select group_concat(value) from generate_series(10,1,-3);"),
        ("desc-order", "select value from generate_series(1,5) order by value desc;"),
        ("columns", "select value, start, stop, step from generate_series(2,8,2);"),
        ("named", "select value from generate_series where start=3 and stop=6;"),
        ("nostop", "select value from generate_series(5) limit 4;"),
        ("empty", "select count(*) from generate_series(5,1);"),
        ("zero-step", "select count(*) from generate_series(1,3,0);"),
        ("join", "select a.value*b.value from generate_series(1,3) a, "
                 "generate_series(1,3) b order by 1;"),
        ("big", "select sum(value), count(*) from generate_series(1,100000);"),
        ("int64", "select value from generate_series(9223372036854775700,"
                  "9223372036854775750,10);"),
        ("text-args", "select group_concat(value) from generate_series('2','5');"),
        ("null-arg", "select count(*) from generate_series(null,5);"),
        ("where-range", "select value from generate_series(1,100) where value "
                        "between 40 and 44;"),
        ("hidden-cols", "select * from generate_series(1,2);"),
        ("explain", "explain query plan select * from generate_series(1,9) "
                    "where value>3;"),
    ]
    return [_c(f"series.{k}", e, s) for k, s in q]


def _rot13_sha1_totype_ieee() -> list[Case]:
    out = []
    for k, s in [
        ("ascii", "select rot13('Hello, World!');"),
        ("twice", "select rot13(rot13('Round Trip 123'));"),
        ("nonascii", "select rot13('café Ünïcode');"),
        ("null", "select rot13(null), typeof(rot13(null));"),
        ("number", "select rot13(12345), typeof(rot13(12345));"),
        ("blob", "select hex(rot13(x'41424344'));"),
        ("collate", "select 'abc' < 'NOP' collate rot13, 'nop' = 'ABC' collate rot13;"),
        ("args", "select rot13('a','b');"),
    ]:
        out.append(_c(f"rot13.{k}", ("rot13",), s))
    for k, s in [
        ("empty", "select sha1('');"),
        ("text", "select sha1('The quick brown fox jumps over the lazy dog');"),
        ("blob", "select sha1(x'00ff00ff');"),
        ("int", "select sha1(1), sha1(1.5);"),
        ("null", "select sha1(null);"),
        ("query", "create table t(a,b); insert into t values(1,'x'),(2,null),(3,x'01');"
                  "\nselect sha1_query('select * from t order by a');"),
        ("query-bad", "select sha1_query('select * from nosuch');"),
        ("query-multi", "create table t(a); insert into t values(1);\n"
                        "select sha1_query('select 1; select a from t;');"),
    ]:
        out.append(_c(f"sha1.{k}", ("sha1",), s))
    for k, s in [
        ("int", "select tointeger(12), tointeger('34'), tointeger(5.0), tointeger(5.5);"),
        ("text", "select tointeger(' 7'), tointeger('7 '), tointeger('0x10'), "
                 "tointeger('1e3');"),
        ("big", "select tointeger('9223372036854775807'), "
                "tointeger('9223372036854775808');"),
        ("blob", "select tointeger(x'0102'), typeof(tointeger(x'0102'));"),
        ("real", "select toreal(1), toreal('2.5'), toreal('abc'), toreal(9007199254740993);"),
        ("realtypes", "select typeof(toreal(3)), typeof(toreal('x')), typeof(toreal(null));"),
        ("neg", "select tointeger('-0'), toreal('-0'), tointeger(-1.0);"),
    ]:
        out.append(_c(f"totype.{k}", ("totype",), s))
    for k, s in [
        ("decompose", "select ieee754(1.0), ieee754(-2.5), ieee754(0.1), ieee754(0.0);"),
        ("compose", "select ieee754(1,0), ieee754(5,-1), ieee754(3,1024);"),
        ("special", "select ieee754(1e308*10), ieee754(-1e308*10);"),
        ("tiny", "select ieee754(4.9e-324), ieee754(2.2250738585072014e-308), "
                 "ieee754(1,-1074);"),
        ("roundtrip", "select ieee754(m,e) = x from (select 123.456 as x, 0 as m, 0 as e) "
                      "where 0; select ieee754(4503599627370497,-52);"),
        ("int", "select ieee754(42), ieee754('3.5');"),
        ("args", "select ieee754(1,2,3);"),
    ]:
        out.append(_c(f"ieee754.{k}", ("ieee754",), s))
    return out


def _regexp_percentile_eval_uuid() -> list[Case]:
    out = []
    for k, s in [
        ("op", "select 'abc' regexp 'b', 'abc' regexp '^b', 'abc' regexp 'c$';"),
        ("classes", "select 'a1b2' regexp '[0-9]', 'abc' regexp '\\d', "
                    "'a b' regexp '\\s', 'x_9' regexp '^\\w+$';"),
        ("quant", "select 'aaa' regexp '^a{3}$', 'aa' regexp '^a{3}$', "
                  "'abab' regexp '^(ab)+$', 'ac' regexp '^ab?c$';"),
        ("alt", "select 'cat' regexp 'dog|cat', 'cow' regexp '^(dog|cat)$';"),
        ("func", "select regexp('o+', 'foo'), regexp('^z', 'foo');"),
        ("null", "select null regexp 'a', 'a' regexp null;"),
        ("bad", "select 'a' regexp '(';"),
        ("bad2", "select 'a' regexp '[a';"),
        ("unicode", "select 'café' regexp 'é', 'naïve' regexp '^na.ve$';"),
        ("filter", "create table w(x); insert into w values('apple'),('banana'),"
                   "('cherry'),('date');\nselect x from w where x regexp '^[a-c].*e' "
                   "order by x;"),
        ("escape", "select 'a.b' regexp 'a\\.b', 'axb' regexp 'a\\.b', "
                   "'a+b' regexp 'a\\+b';"),
        ("anchors-mid", "select 'xay' regexp 'a', 'xay' regexp '^a$';"),
    ]:
        out.append(_c(f"regexp.{k}", ("regexp",), s))
    for k, s in [
        ("median", "create table v(x); insert into v values(1),(2),(3),(4),(100);\n"
                   "select percentile(x,50) from v;"),
        ("quartiles", "create table v(x); insert into v values(1),(2),(3),(4),(5),(6);\n"
                      "select percentile(x,25), percentile(x,75), percentile(x,0), "
                      "percentile(x,100) from v;"),
        ("nulls", "create table v(x); insert into v values(null),(5),(null),(7);\n"
                  "select percentile(x,50) from v;"),
        ("empty", "create table v(x);\nselect percentile(x,50) from v;"),
        ("badp", "create table v(x); insert into v values(1);\n"
                 "select percentile(x,101) from v;"),
        ("varp", "create table v(x); insert into v values(1),(2);\n"
                 "select percentile(x,x) from v;"),
        ("text", "create table v(x); insert into v values('a');\n"
                 "select percentile(x,50) from v;"),
        ("group", "create table v(g,x); insert into v values(1,10),(1,20),(2,5),(2,7),"
                  "(2,9);\nselect g, percentile(x,50) from v group by g;"),
        ("window", "create table v(x); insert into v values(1),(2),(3),(4);\n"
                   "select x, percentile(x,50) over (order by x rows between 1 "
                   "preceding and 1 following) from v;"),
    ]:
        out.append(_c(f"percentile.{k}", ("percentile",), s))
    for k, s in [
        ("simple", "select eval('select 1+2');"),
        ("rows", "create table t(a,b); insert into t values(1,2),(3,4);\n"
                 "select eval('select a,b from t order by a');"),
        ("sep", "create table t(a,b); insert into t values(1,2),(3,4);\n"
                "select eval('select a,b from t order by a', '|');"),
        ("ddl", "select eval('create table z(q); insert into z values(9)');\n"
                "select * from z;"),
        ("error", "select eval('select * from nosuch');"),
        ("null", "select eval(null), typeof(eval('select null'));"),
        ("multi", "select eval('select 1; select 2; select 3', ',');"),
    ]:
        out.append(_c(f"eval.{k}", ("eval",), s))
    for k, s in [
        ("shape", "select length(uuid()), uuid() glob "
                  "'????????-????-4???-[89ab]???-????????????';"),
        ("distinct", "select count(distinct uuid()) from generate_series(1,200);"),
        ("str", "select uuid_str('A0EEBC99-9C0B-4EF8-BB6D-6BB9BD380A11'), "
                "uuid_str('{a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11}');"),
        ("blob", "select hex(uuid_blob('a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11'));"),
        ("roundtrip", "select uuid_str(uuid_blob('a0eebc999c0b4ef8bb6d6bb9bd380a11'));"),
        ("bad", "select uuid_str('not-a-uuid'), uuid_blob('xyz'), uuid_str(x'0102');"),
        ("fromblob", "select uuid_str(x'a0eebc999c0b4ef8bb6d6bb9bd380a11');"),
        ("blobshape", "select length(uuid_blob(uuid())), typeof(uuid_blob(uuid()));"),
    ]:
        out.append(_c(f"uuid.{k}", ("uuid", "series"), s))
    return out


def _vtabs() -> list[Case]:
    out = []
    data = {
        "plain.csv": "1,alpha\n2,beta\n3,gamma\n",
        "header.csv": "id,name,score\n1,ann,9.5\n2,bob,\n3,\"c, d\",7\n",
        "quoted.csv": '1,"has ""quote"""\n2,"multi\nline"\n',
        "ragged.csv": "1,a\n2\n3,c,extra\n",
    }
    for k, s in [
        ("plain", "create virtual table temp.c using csv(filename='/data/plain.csv');\n"
                  "select * from c;"),
        ("header", "create virtual table temp.c using csv(filename='/data/header.csv', "
                   "header=yes);\nselect * from c; select typeof(score) from c;"),
        ("schema", "create virtual table temp.c using csv(filename='/data/header.csv', "
                   "header=yes);\n.schema c\npragma table_info(c);"),
        ("columns", "create virtual table temp.c using csv(filename='/data/plain.csv', "
                    "columns=4);\nselect * from c;"),
        ("explicit-schema", "create virtual table temp.c using csv(filename="
                            "'/data/plain.csv', schema='create table x(n int, w text)');"
                            "\nselect n+1, upper(w) from c;"),
        ("data-arg", "create virtual table temp.c using csv(data='a,b\n1,2\n', "
                     "header=on);\nselect * from c;"),
        ("quoted", "create virtual table temp.c using csv(filename='/data/quoted.csv');\n"
                   "select c0, length(c1), c1 from c;"),
        ("ragged", "create virtual table temp.c using csv(filename='/data/ragged.csv');\n"
                   "select * from c;"),
        ("missing", "create virtual table temp.c using csv(filename='/data/nosuch.csv');"),
        ("bad-arg", "create virtual table temp.c using csv(filename='/data/plain.csv', "
                    "bogus=1);"),
        ("both", "create virtual table temp.c using csv(filename='/data/plain.csv', "
                 "data='1');"),
        ("readonly", "create virtual table temp.c using csv(filename='/data/plain.csv');\n"
                     "insert into c values(4,'delta');"),
        ("join", "create virtual table temp.c using csv(filename='/data/plain.csv');\n"
                 "create table n(k int, v); insert into n values(1,'x'),(3,'z');\n"
                 "select c.c1, n.v from c join n on n.k=c.c0;"),
        ("aggregate", "create virtual table temp.c using csv(filename='/data/header.csv',"
                      " header=yes);\nselect count(*), sum(score), max(name) from c;"),
    ]:
        out.append(_c(f"csv.{k}", ("csv",), s, kind="file", files=data,
                      op="builtin.csv"))
    tree = ("create table g(id integer primary key, parent int, name text);\n"
            "create index g_p on g(parent);\n"
            "insert into g values(1,null,'root'),(2,1,'a'),(3,1,'b'),(4,2,'a1'),"
            "(5,2,'a2'),(6,4,'a11'),(7,3,'b1');\n"
            "create virtual table temp.ct using transitive_closure(tablename='g', "
            "idcolumn='id', parentcolumn='parent');\n")
    for k, s in [
        ("all", "select id, depth from ct where root=1 order by id;"),
        ("sub", "select id, depth from ct where root=2 order by id;"),
        ("depth", "select id from ct where root=1 and depth<=1 order by id;"),
        ("join", "select g.name from ct join g on g.id=ct.id where ct.root=2 "
                 "and ct.depth>0 order by g.name;"),
        ("override", "create table h(x integer primary key, p int);\n"
                     "insert into h values(10,null),(11,10),(12,11);\n"
                     "select id from ct where root=10 and tablename='h' and "
                     "idcolumn='x' and parentcolumn='p';"),
        ("noroot", "select count(*) from ct;"),
        ("leaf", "select id, depth from ct where root=7;"),
        ("columns", "select * from ct where root=4;"),
    ]:
        out.append(_c(f"closure.{k}", ("closure",), tree + s, op="builtin.closure"))
    fz = ("create table fd(ruleset, cfrom, cto, cost);\n"
          "insert into fd values(0,'','a',100),(0,'b','',87),(0,'o','oe',38),"
          "(0,'oe','o',40),(1,'e','i',50),(1,'','s',30);\n"
          "create virtual table f using fuzzer(fd);\n")
    for k, s in [
        ("basic", "select word, distance from f where word match 'bo' and distance<200;"),
        ("limit", "select word, distance from f where word match 'boo' limit 6;"),
        ("ruleset", "select word, distance from f where word match 'boo' and ruleset=0 "
                    "and distance<90;"),
        ("join", "create table vocab(w text primary key); insert into vocab "
                 "values('abo'),('o'),('boe'),('xyz');\n"
                 "select f.word, f.distance from f, vocab where f.word match 'bo' "
                 "and f.distance<300 and f.word=vocab.w;"),
        ("nomatch", "select count(*) from f where word match '' and distance<50;"),
        ("badtable", "create virtual table f2 using fuzzer(nosuch);"),
        ("badcost", "create table fb(a,b,c,d); insert into fb values(0,'a','b',-5);\n"
                    "create virtual table f3 using fuzzer(fb);"),
    ]:
        out.append(_c(f"fuzzer.{k}", ("fuzzer",), fz + s, op="builtin.fuzzer"))
    am = ("create table vocab(w text); create index vw on vocab(w);\n"
          "insert into vocab values('hello'),('help'),('hallo'),('world'),"
          "('word'),('hola');\n"
          "create table costs(ilang, cfrom, cto, cost);\n"
          "insert into costs values(0,'','?',100),(0,'?','',100),(0,'?','?',150),"
          "(0,'e','a',30),(1,'','?',90),(1,'?','',90),(1,'?','?',90);\n"
          "create virtual table m using approximate_match(vocabulary_table=vocab,"
          " vocabulary_word=w, edit_distances=costs);\n")
    for k, s in [
        ("basic", "select word, distance from m where word match 'helo' and distance<200;"),
        ("exact", "select word, distance from m where word match 'world' and distance<1;"),
        ("prefix", "select word, distance from m where word match 'hel*' and distance<100;"),
        ("cheap-sub", "select word, distance from m where word match 'hollo' and "
                      "distance<200 order by distance, word;"),
        ("columns", "select * from m where word match 'wrd' and distance<151;"),
        ("badtable", "create virtual table m2 using approximate_match("
                     "vocabulary_table=nosuch, edit_distances=costs);"),
    ]:
        out.append(_c(f"amatch.{k}", ("amatch",), am + s, op="builtin.amatch"))
    sp = ("create virtual table temp.s using spellfix1;\n"
          "insert into s(word) values('apple'),('apply'),('ample'),('maple'),"
          "('banana'),('bandana'),('orange');\n")
    for k, s in [
        ("match", "select word, distance from s where word match 'aple' and top=3;"),
        ("scope", "select word from s where word match 'banan' and scope=1 and top=5;"),
        ("columns", "select word, rank, distance, langid, score, matchlen from s "
                    "where word match 'appel' and top=2;"),
        ("editdist", "select spellfix1_editdist('kitten','sitting'), "
                     "spellfix1_editdist('flaw','lawn'), spellfix1_editdist('',''), "
                     "spellfix1_editdist('abc','abc');"),
        ("phonehash", "select spellfix1_phonehash('Thompson'), "
                      "spellfix1_phonehash('tomson'), spellfix1_phonehash('');"),
        ("translit", "select spellfix1_translit('Ünïcödé café'), "
                     "spellfix1_translit('ﬁ');"),
        ("scriptcode", "select spellfix1_scriptcode('hello'), "
                       "spellfix1_scriptcode('Привет'), spellfix1_scriptcode('γεια');"),
        ("editdist3", "select editdist3('Paris','Pariss'), editdist3('ab','ba');"),
        ("delete", "delete from s where word='apple';\n"
                   "select word from s where word match 'apple' and top=2;"),
        ("vocab", "select count(*) from s_vocab;"),
        ("soundslike", "insert into s(word,soundslike) values('phone','fone');\n"
                       "select word from s where word match 'fone' and top=1;"),
    ]:
        out.append(_c(f"spellfix.{k}", ("spellfix",), sp + s, op="builtin.spellfix"))
    nc = ("create table dict(word text unique);\n"
          "insert into dict values('chair'),('chalk'),('champ'),('chant'),('chaos'),"
          "('cheap'),('Chart'),('cha');\n")
    for k, s in [
        ("basic", "select next_char('cha','dict','word');"),
        ("empty", "select next_char('','dict','word');"),
        ("none", "select next_char('zz','dict','word');"),
        ("where", "select next_char('cha','dict','word','length(word)>4');"),
        ("collate", "select next_char('cha','dict','word',null,'nocase');"),
        ("bad", "select next_char('cha','nosuch','word');"),
    ]:
        out.append(_c(f"nextchar.{k}", ("nextchar",), nc + s, op="builtin.nextchar"))
    for k, s in [
        ("range", "create virtual table temp.n using wholenumber;\n"
                  "select value from n where value between 5 and 9;"),
        ("ops", "create virtual table temp.n using wholenumber;\n"
                "select count(*) from n where value>10 and value<=20; "
                "select value from n where value<4;"),
        ("join", "create virtual table temp.n using wholenumber;\n"
                 "select group_concat(value) from n where value between 1 and 30 "
                 "and value%7=0;"),
        ("unbounded", "create virtual table temp.n using wholenumber;\n"
                      "select value from n where value>4294967290 limit 3;"),
    ]:
        out.append(_c(f"wholenumber.{k}", ("wholenumber",), s,
                      op="builtin.wholenumber"))
    un = ("attach ':memory:' as a2;\n"
          "create table t1(id integer primary key, v); insert into t1 values(1,'a'),"
          "(2,'b');\ncreate table a2.t2(id integer primary key, v); insert into a2.t2 "
          "values(10,'x'),(11,'y');\n")
    for k, s in [
        ("basic", "create virtual table temp.u using unionvtab(\"values"
                  "('main','t1',1,5),('a2','t2',10,20)\");\nselect * from u;"),
        ("range", "create virtual table temp.u using unionvtab(\"values"
                  "('main','t1',1,5),('a2','t2',10,20)\");\n"
                  "select v from u where id>=10;"),
        ("overlap", "create virtual table temp.u using unionvtab(\"values"
                    "('main','t1',1,15),('a2','t2',10,20)\");"),
        ("badcols", "create table a2.t3(q); create virtual table temp.u using unionvtab("
                    "\"values('main','t1',1,5),('a2','t3',10,20)\");"),
        ("missing", "create virtual table temp.u using unionvtab(\"values"
                    "('main','nosuch',1,5)\");"),
        ("rowid", "create virtual table temp.u using unionvtab(\"values"
                  "('main','t1',1,5),('a2','t2',10,20)\");\n"
                  "select rowid, id from u where rowid between 2 and 10;"),
    ]:
        out.append(_c(f"unionvtab.{k}", ("unionvtab",), un + s, op="builtin.unionvtab"))
    return out


def _connections() -> list[Case]:
    """Present in every connection the shell opens: after `.open`, ATTACH, .clone."""
    every = ("series", "rot13", "regexp")
    return [
        _c("conn.reopen", every,
           "select rot13('abc');\n.open :memory:\n" + L +
           "select rot13('abc'), 'x' regexp 'x', count(*) from generate_series(1,3);",
           op="builtin.every-connection"),
        _c("conn.file", every,
           ".open /data/one.db\n" + L + "create table t(x); insert into t "
           "select value from generate_series(1,4);\n.open /data/two.db\n" + L +
           "attach '/data/one.db' as o;\nselect rot13(group_concat(x)) from o.t;",
           kind="file", op="builtin.every-connection"),
        _c("conn.backup", ("series",),
           "create table t(x); insert into t select value from generate_series(1,5);\n"
           ".backup /data/b.db\n.open /data/b.db\n" + L +
           "select count(*), (select count(*) from generate_series(1,9)) from t;",
           kind="file", op="builtin.every-connection"),
        _c("conn.all-at-once", ("amatch", "closure", "csv", "eval", "fuzzer", "ieee754",
                                "nextchar", "percentile", "regexp", "rot13", "series",
                                "sha1", "spellfix", "totype", "unionvtab", "uuid",
                                "wholenumber"),
           "select rot13('x'), sha1('x'), tointeger('5'), ieee754(2.0), 'a' regexp 'a', "
           "eval('select 7'), length(uuid());\n"
           "select count(*) from generate_series(1,3);",
           op="builtin.every-connection"),
    ]


def build() -> list[Case]:
    cases = _series() + _rot13_sha1_totype_ieee() + _regexp_percentile_eval_uuid() \
        + _vtabs() + _connections()
    keys = [c.key for c in cases]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate builtin case key")
    return cases
