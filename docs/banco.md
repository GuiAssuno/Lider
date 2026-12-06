```
               List of relations
 Schema |         Name          | Type  | Owner 
--------+-----------------------+-------+-------
 public | atletas               | table | lider
 public | campeao_tags          | table | lider
 public | campeoes              | table | lider
 public | partida_participantes | table | lider
 public | partida_time_resumo   | table | lider
 public | partidas              | table | lider
 public | refresh_tokens        | table | lider
 public | schema_migrations     | table | lider
 public | time_membros          | table | lider
 public | times                 | table | lider
 public | usuarios              | table | lider
```


```
                                 Table "public.campeoes"
    Column     |           Type           | Collation | Nullable |        Default        
---------------+--------------------------+-----------+----------+-----------------------
 id            | integer                  |           | not null | 
 chave         | character varying(64)    |           | not null | 
 nome          | character varying(80)    |           | not null | 
 icone_url     | character varying(500)   |           | not null | ''::character varying
 patch         | character varying(20)    |           | not null | ''::character varying
 atualizado_em | timestamp with time zone |           | not null | now()
Indexes:
    "campeoes_pkey" PRIMARY KEY, btree (id)
    "campeoes_chave_key" UNIQUE CONSTRAINT, btree (chave)
Referenced by:
    TABLE "campeao_tags" CONSTRAINT "campeao_tags_campeao_id_fkey" FOREIGN KEY (campeao_id) REFERENCES campeoes(id) ON DELETE CASCADE
    TABLE "partida_participantes" CONSTRAINT "partida_participantes_campeao_id_fkey" FOREIGN KEY (campeao_id) REFERENCES campeoes(id) ON DELETE RESTRICT
```


```
                                  Table "public.atletas"
    Column     |           Type           | Collation | Nullable |         Default         
---------------+--------------------------+-----------+----------+-------------------------
 puuid         | character varying(78)    |           | not null | 
 nick          | character varying(64)    |           | not null | 
 tag           | character varying(16)    |           | not null | 
 regiao        | character varying(10)    |           | not null | 'BR'::character varying
 nivel         | integer                  |           | not null | 1
 icone_url     | character varying(500)   |           | not null | ''::character varying
 criado_em     | timestamp with time zone |           | not null | now()
 atualizado_em | timestamp with time zone |           | not null | now()
Indexes:
    "atletas_pkey" PRIMARY KEY, btree (puuid)
    "idx_atletas_nick_tag" btree (lower(nick::text), lower(tag::text))
Check constraints:
    "atletas_nivel_check" CHECK (nivel >= 1)
    "atletas_regiao_check" CHECK (regiao::text = ANY (ARRAY['BR'::character varying, 'NA'::character varying, 'EUW'::character varying, 'EUNE'::character varying, 'LAN'::character varying, 'KR'::character varying]::text[]))
Referenced by:
    TABLE "partida_participantes" CONSTRAINT "partida_participantes_atleta_puuid_fkey" FOREIGN KEY (atleta_puuid) REFERENCES atletas(puuid) ON DELETE RESTRICT
    TABLE "time_membros" CONSTRAINT "time_membros_atleta_puuid_fkey" FOREIGN KEY (atleta_puuid) REFERENCES atletas(puuid) ON DELETE CASCADE
    TABLE "usuarios" CONSTRAINT "usuarios_atleta_puuid_fkey" FOREIGN KEY (atleta_puuid) REFERENCES atletas(puuid) ON DELETE SET NULL
```

```

```