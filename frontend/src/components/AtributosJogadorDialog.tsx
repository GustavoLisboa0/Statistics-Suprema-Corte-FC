import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { toast } from "sonner";

import {
  ATRIBUTOS,
  NIVEIS_PRIORIDADE,
  NIVEL_PADRAO,
  PESOS_PREF,
  PESO_PADRAO,
  TROCA_PREFERENCIAS,
  type TrocaPref,
  fetchAtributos,
  fetchCatalogo,
  salvarAtributos,
  type AtributoId,
} from "@/lib/escalacao";
import { POSITION_LABELS, type Player } from "@/lib/football";
import { NumberInput } from "@/components/NumberInput";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

type Props = {
  player: Player | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

/**
 * Atributos (notas de 1 a 100), características e nota interna de um jogador.
 * Só administrador abre isto — a API recusa quem não é editor.
 */
export function AtributosJogadorDialog({ player, open, onOpenChange }: Props) {
  const qc = useQueryClient();
  const { data: todos, isLoading } = useQuery({
    queryKey: ["atributos"],
    queryFn: fetchAtributos,
    enabled: open,
  });
  const { data: catalogo } = useQuery({
    queryKey: ["escalacao-catalogo"],
    queryFn: fetchCatalogo,
    enabled: open,
  });
  const atual = todos?.find((a) => a.jogador_id === player?.id);

  const [valores, setValores] = useState<Record<AtributoId, string>>(
    Object.fromEntries(ATRIBUTOS.map((a) => [a.id, ""])) as Record<AtributoId, string>,
  );
  const [carac, setCarac] = useState<string[]>([]);
  const [nota, setNota] = useState("");
  const [prioridades, setPrioridades] = useState<Record<string, number>>({});
  const [trocaPref, setTrocaPref] = useState<TrocaPref | "nenhuma">("nenhuma");
  const [peso, setPeso] = useState<number>(PESO_PADRAO);

  // Posições que o escalador usa (goleiro é fixo e não entra na rotação).
  const posicoesDeLinha = (player?.positions ?? []).filter((p) => p !== "goleiro");

  useEffect(() => {
    if (!open) return;
    setValores(
      Object.fromEntries(
        ATRIBUTOS.map((a) => [a.id, atual?.[a.id] ? String(atual[a.id]) : ""]),
      ) as Record<AtributoId, string>,
    );
    setCarac(atual?.caracteristicas ?? []);
    setNota(atual?.nota ?? "");
    setTrocaPref(atual?.troca_pref ?? "nenhuma");
    setPeso(atual?.peso_pref ?? PESO_PADRAO);
    // Mostra o que o sistema usa de verdade: o salvo, ou o padrão pela ordem das posições.
    setPrioridades(
      Object.fromEntries(
        (player?.positions ?? []).map((pos, i) => [
          pos,
          atual?.prioridades?.[pos] ?? NIVEL_PADRAO[Math.min(i, NIVEL_PADRAO.length - 1)],
        ]),
      ),
    );
  }, [open, atual, player]);

  const salvar = useMutation({
    mutationFn: () =>
      salvarAtributos(player!.id, {
        ...(Object.fromEntries(
          ATRIBUTOS.map((a) => [a.id, Number(valores[a.id]) || null]),
        ) as Record<AtributoId, number | null>),
        caracteristicas: carac,
        prioridades: Object.fromEntries(posicoesDeLinha.map((p) => [p, prioridades[p]])),
        troca_pref: trocaPref === "nenhuma" ? null : trocaPref,
        peso_pref: peso,
        nota: nota.trim() || null,
      }),
    onSuccess: () => {
      toast.success(`Atributos de ${player?.nickname || player?.name} salvos.`);
      qc.invalidateQueries({ queryKey: ["atributos"] });
      onOpenChange(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const alternar = (id: string) =>
    setCarac((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto bg-card sm:max-w-xl sm:rounded-2xl">
        <DialogHeader>
          <DialogTitle className="text-base leading-snug">
            Atributos de {player?.nickname || player?.name}
          </DialogTitle>
          <DialogDescription>
            Só administradores veem isto. Serve para o escalador montar o time; nada disto aparece
            no PDF. Campo vazio vale 50.
          </DialogDescription>
        </DialogHeader>

        {isLoading ? (
          <Skeleton className="h-48 w-full" />
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {ATRIBUTOS.map((a) => (
                <div key={a.id} className="space-y-1">
                  <Label htmlFor={`attr-${a.id}`}>{a.nome}</Label>
                  <NumberInput
                    id={`attr-${a.id}`}
                    value={valores[a.id]}
                    onChange={(v) => setValores((s) => ({ ...s, [a.id]: v }))}
                    min={1}
                    max={100}
                    maxDigits={3}
                    placeholder="50"
                  />
                </div>
              ))}
            </div>

            {posicoesDeLinha.length > 0 && (
              <div className="space-y-2">
                <Label>Prioridade por posição</Label>
                <p className="text-xs text-muted-foreground">
                  De 1 a 5: quanto o escalador deve preferir pôr o jogador ali. 5 = sempre que
                  possível; 3 = meio a meio; 1 = só se precisar. Quando dois jogadores disputam a
                  mesma posição, a maior prioridade fica com ela.
                </p>
                <div className="space-y-2">
                  {posicoesDeLinha.map((pos) => (
                    <div
                      key={pos}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-2.5"
                    >
                      <span className="text-sm font-semibold">{POSITION_LABELS[pos]}</span>
                      <div
                        role="radiogroup"
                        aria-label={`Prioridade em ${POSITION_LABELS[pos]}`}
                        className="flex gap-1"
                      >
                        {NIVEIS_PRIORIDADE.map((n) => {
                          const ativo = prioridades[pos] === n.valor;
                          return (
                            <button
                              key={n.valor}
                              type="button"
                              role="radio"
                              aria-checked={ativo}
                              title={n.nome}
                              onClick={() => setPrioridades((s) => ({ ...s, [pos]: n.valor }))}
                              className={cn(
                                "num size-11 rounded-lg border text-base transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                                ativo
                                  ? "border-accent bg-accent font-bold text-accent-foreground"
                                  : "bg-card text-muted-foreground hover:bg-raised",
                              )}
                            >
                              {n.valor}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="troca-pref">Quando prefere ser substituído</Label>
                <p className="text-xs text-muted-foreground">
                  É só uma preferência: o escalador tenta respeitar, sem mudar o tempo de jogo de
                  ninguém. Dá para ajustar numa partida específica, na própria escalação.
                </p>
                <Select
                  value={trocaPref}
                  onValueChange={(v) => setTrocaPref(v as TrocaPref | "nenhuma")}
                >
                  <SelectTrigger id="troca-pref" className="h-11 sm:max-w-xs">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="nenhuma">Sem preferência</SelectItem>
                    {TROCA_PREFERENCIAS.map((t) => (
                      <SelectItem key={t.valor} value={t.valor}>
                        {t.nome}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>Peso da vontade dele</Label>
                <p className="text-xs text-muted-foreground">
                  De 1 a 5. Quando as vontades se chocam, quem pesa mais é atendido primeiro — e
                  quem pesa mais também tende a começar de titular, a não ser que prefira começar no
                  banco. Ex.: quem organiza o time = 5, convidado = 1.
                </p>
                <div
                  role="radiogroup"
                  aria-label="Peso da vontade"
                  className="flex flex-wrap gap-1"
                >
                  {PESOS_PREF.map((p) => {
                    const ativo = peso === p.valor;
                    return (
                      <button
                        key={p.valor}
                        type="button"
                        role="radio"
                        aria-checked={ativo}
                        title={p.nome}
                        onClick={() => setPeso(p.valor)}
                        className={cn(
                          "num size-11 rounded-lg border text-base transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                          ativo
                            ? "border-accent bg-accent font-bold text-accent-foreground"
                            : "bg-card text-muted-foreground hover:bg-raised",
                        )}
                      >
                        {p.valor}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <Label>Características</Label>
              <p className="text-xs text-muted-foreground">
                Clique para marcar. O sistema usa para escolher quem joga onde e para as regras de
                composição (ex.: um volante canhoto).
              </p>
              <div className="flex flex-wrap gap-2">
                {(catalogo?.caracteristicas ?? []).map((c) => {
                  const marcada = carac.includes(c.id);
                  return (
                    <button
                      key={c.id}
                      type="button"
                      aria-pressed={marcada}
                      onClick={() => alternar(c.id)}
                      className={cn(
                        "min-h-11 rounded-full border px-4 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        marcada
                          ? "border-accent bg-accent font-bold text-accent-foreground"
                          : "bg-card text-muted-foreground hover:bg-raised",
                      )}
                    >
                      {c.nome}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1">
              <Label htmlFor="attr-nota">Anotação (opcional)</Label>
              <Textarea
                id="attr-nota"
                value={nota}
                onChange={(e) => setNota(e.target.value)}
                maxLength={1000}
                rows={3}
                placeholder="Ex.: rende mais jogando pela direita."
              />
            </div>
          </div>
        )}

        <DialogFooter className="gap-2">
          <Button variant="outline" className="min-h-11" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button
            className="min-h-11"
            onClick={() => salvar.mutate()}
            disabled={salvar.isPending || isLoading}
          >
            <Save aria-hidden="true" /> Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
