# Copista mini

O Copista mini é um pequeno posto de digitalização para Linux: uma janela que mostra a imagem ao vivo de um scanner
de livros de câmara por cima e tira as fotografias, à mão ou sozinho. Só fotografa; o tratamento (separar as
páginas, planificá-las, exportar) é trabalho do [Copista para Mac](https://github.com/joseruimemory/Copista). Deixa
um portátil velho ficar ao pé do scanner a fotografar capas e páginas em quantidade, sem prender um Mac. O Copista
mini tem um repositório próprio, o Copista-mini; o do Copista para Mac é outro.

**Estado: versão 0.0.1, uma primeira versão.** Foi experimentado num portátil (Omarchy, um Arch Linux com
Hyprland) com um scanner de livros. O Auto foi provado em sequências simuladas (os testes mais abaixo) e
experimentado no scanner com um livro e com o tapete vazio, e ainda não numa sessão com livros a sério. Há arestas
por limar.

*Read in English: [README.md](README.md).*

*Imagem da janela: em breve.*

## O que faz

- **Imagem ao vivo** do vidro do scanner, a partir do próprio fluxo dele, na resolução máxima.
- **O disparador**, ou a barra de espaços: a imagem seguinte é a fotografia. Um clarão no vidro e um «toc» curto
  dizem que foi tirada.
- **Auto**: depois de alguma coisa se mexer (uma página virada, uma capa pousada) e de a imagem ficar parada um
  instante (0,8 s), tira uma fotografia. Uma mão que passe sobre a mesma página não a faz tirar outra, uma mudança de
  luz sozinha não conta como movimento, e tirado o livro não fotografa nada até se pousar o seguinte; uma capa lisa
  que encha a maior parte da imagem é um livro, e é fotografada. Ligar o Auto com um livro já no sítio fotografa-o
  uma vez. O Auto espera que o livro tenha nome. Os estados, a lógica e os limiares são os da fotografia automática
  do Copista para Mac, no modo de partida, e o teste do tapete vazio também: nada no tapete se destaca com um
  contorno nítido em forma de caixa (a luz do candeeiro no tapete e os pesos de vidro redondos não o têm).
- **Ficheiros**: uma pasta por livro, `~/Copista/<livro>/0001.jpg`, `0002.jpg`, … (no nome da pasta, as barras
  passam a traços e os pontos do princípio caem), cada um o JPEG do próprio
  scanner na resolução máxima, gravado tal como vem (sem descodificar nem comprimir de novo). A numeração continua a
  seguir ao número mais alto da pasta, e nenhum ficheiro é escrito por cima de outro. Ao lado do disparador vê-se
  quantas fotografias tem a pasta do livro.
- **O ecrã não se apaga** enquanto a janela está aberta: com o Auto ligado ninguém toca no teclado, e a sessão não
  pode bloquear nem apagar o ecrã a meio de um livro.
- Claro e escuro, como o sistema preferir. O desenho é o do Copista para Mac.

A janela está em português de Portugal quando a língua do sistema é o português, e em inglês nos outros casos (o
`--lang` escolhe), com as palavras do Copista para Mac onde ele tem a mesma coisa a dizer. Na placa: LIVRO,
FOTOGRAFIAS e AUTO; por cima do Auto, o estado: VIRA A PÁGINA, A MEXER…, NÃO MEXAS, À ESPERA
DO LIVRO. No vidro: SEM SCANNER, A ABRIR O SCANNER, NÃO GRAVOU, FALTA O V4L2SRC DO GSTREAMER.

## Requisitos

- Linux com GTK 4.16 ou mais recente, GStreamer 1.x com o módulo Video4Linux (`v4l2src`), Python 3 com PyGObject,
  NumPy e Pillow. O `pw-play` do PipeWire toca o som do disparador; sem ele, a app fica calada.
- Um scanner de câmara por cima, ou uma câmara de documentos, que o Linux veja como câmara UVC (USB Video Class)
  normal e que envie MJPG. Foi experimentado com um scanner de livros a 5104 × 3828 em MJPG, a 10 imagens por
  segundo; para outro scanner, põe-se a resolução máxima dele em `WIDTH, HEIGHT, FPS`, no princípio de
  `copista_mini.py` (o `v4l2-ctl --list-formats-ext -d /dev/videoN` mostra o que uma câmara oferece).
- A imagem ao vivo descodifica cada fotograma a um quarto do tamanho: num portátil de dois núcleos de 2017, gasta
  cerca de meio núcleo. Com o Auto ligado, o teste do tapete vazio corre duas vezes por segundo, cerca de 20 a
  30 ms de cada vez nesse portátil.

Os pacotes:

| | Arch Linux (experimentado) | Debian 13 | Fedora |
|---|---|---|---|
| Python, PyGObject | `python`, `python-gobject` | `python3-gi` | `python3-gobject` |
| GTK 4 | `gtk4` | `gir1.2-gtk-4.0` | `gtk4` |
| GStreamer | `gstreamer`, `gst-plugins-base`, `gst-plugins-good` | `gir1.2-gstreamer-1.0`, `gstreamer1.0-plugins-base`, `gstreamer1.0-plugins-good` | `gstreamer1`, `gstreamer1-plugins-base`, `gstreamer1-plugins-good` |
| NumPy, Pillow | `python-numpy`, `python-pillow` | `python3-numpy`, `python3-pil` | `python3-numpy`, `python3-pillow` |
| `pw-play` (opcional) | `pipewire` | `pipewire-bin` | `pipewire-utils` |

Só a coluna do Arch Linux foi instalada e posta a correr; os nomes do Debian e do Fedora foram confirmados nas
listas de pacotes dessas distribuições.

No Arch Linux:

```sh
sudo pacman -S --needed python python-gobject gtk4 gstreamer gst-plugins-base gst-plugins-good python-numpy python-pillow
```

## Instalar e abrir

Para experimentar, na pasta deste repositório (Copista-mini):

```sh
python3 copista_mini.py
```

Para o instalar só para o utilizador, com uma entrada no menu das aplicações:

```sh
./install.sh
```

Copia a app para `~/.local/share/copista-mini` e escreve `~/.local/share/applications/copista-mini.desktop`, a
partir do modelo `copista-mini.desktop` (dentro de `$XDG_DATA_HOME` em vez de `~/.local/share`, se estiver
definido). Nada fica instalado no sistema; para actualizar, corre-se outra vez. Para o tirar, apagam-se esses dois,
e `~/.config/copista-mini`, onde fica o nome do último livro.

Opções:

```
--book NOME          o nome do livro (de partida, o último usado; também --livro)
--device /dev/videoN o dispositivo de vídeo do scanner
--lang pt|en         a língua da janela (de partida, a do sistema)
--version            a versão
```

**Qual das câmaras é o scanner.** Se o `--device` não disser qual é, o Copista mini usa a primeira câmara USB. Uma
câmara embutida que não esteja ligada por USB (a de um MacBook) nunca é escolhida, e uma câmara USB numa porta que
o sistema dá como fixa (quase sempre a câmara embutida de um portátil) só quando não houver outra. Se não encontrar
o scanner, di-lo no vidro e continua à procura, de 2 em 2 segundos, por isso o scanner pode ligar-se com a app já
aberta. Diz o mesmo quando o scanner está ligado mas não abre (o dispositivo está ocupado, ou não oferece
`WIDTH × HEIGHT` em MJPG); a razão aparece no terminal.

**Como se usa.** Escreve-se o nome do livro (o disparador fica desligado enquanto não houver nome), carrega-se em
Enter, em Esc ou no vidro, e a barra de espaços volta a ser o disparador. O nome do livro fica lembrado para a
vez seguinte. O sítio para onde vão as fotografias diz-se num só lugar, `BASE`, no princípio de `copista_mini.py`.
Só abre uma janela: abrir a app outra vez traz essa janela para a frente, e as opções novas não contam.

## As fotografias e o Copista para Mac

O Copista mini faz as mesmas fotografias intactas que o Copista para Mac guarda na pasta `originals` de cada
livro. Para as tratar, leva-se a pasta do livro para o Mac e dão-se as fotografias ao Copista para Mac, por exemplo
com a ferramenta de linha de comandos dele:

```sh
copista-cli process ~/Copista/o-meu-livro/*.jpg --book ~/Pictures/Copista/o-meu-livro
```

## Para testes e scripts

- Com a janela aberta, o `SIGUSR1` tira uma fotografia e o `SIGUSR2` liga ou desliga o Auto, como o disparador e a
  tecla Auto: `pkill -USR1 -f 'python3? .*copista_mini\.py'`. (Antes de a janela abrir, qualquer dos dois fecha a
  app.)
- `COPISTA_MINI_SCHEME=light` ou `dark` força um dos dois.
- `COPISTA_MINI_SNAPSHOT=ficheiro.png`, e depois `SIGHUP`, grava a janela tal como o GTK a desenha, ao dobro do
  tamanho.

O Auto está em `autocapture.py` e o teste do tapete vazio em `emptymat.py`, que só precisam do NumPy. Têm um teste
próprio, com páginas, mãos, capas, mudanças de luz e o tapete vazio simulados, e as imagens do próprio teste do
tapete vazio do Copista para Mac; precisa do NumPy e do Pillow, e de nenhum scanner nem ecrã:

```sh
python3 test_auto.py              # um livro aberto simulado num tapete escuro
python3 test_auto.py PASTA        # três fotogramas verdadeiros seguidos, 0001.jpg a 0003.jpg, com um livro no sítio
```

Mostra cada caso e acaba com «24 of 24 as expected»; sai com 0 quando todos passam.

## Ficheiros

- `copista_mini.py`: a app.
- `autocapture.py`: o Auto, quando tirar uma fotografia.
- `emptymat.py`: se o tapete está vazio, o teste do Copista para Mac.
- `test_auto.py`: o teste do Auto e do tapete vazio.
- `install.sh`, `copista-mini.desktop`, `copista-mini.svg`: a instalação para um utilizador, a entrada do menu, o
  ícone.
- `shutter.wav`: o som do disparador, o mesmo do Copista para Mac.

## Licença

MIT: ver [LICENSE](LICENSE).
