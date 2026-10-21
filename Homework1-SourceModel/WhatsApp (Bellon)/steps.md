# Guide to capture Whatsapp packets

## Tools

- Wireshark
- Python

## Actions

| Fase | Azione                                      | Durata indicativa |
|------|---------------------------------------------|-------------------|
| A    | WhatsApp aperto, senza inviare nulla        | 60 s              |
| B    | Invio di 10 messaggi di testo, uno ogni 5 s | 50 s              |
| C    | Pausa senza invii                           | 30 s              |
| D    | Invio di 3 file di dimensioni diverse       | 60-120 s          |
| E    | Pausa finale                                | 30 s              |

## Analyze endpoints

For IPv4
- 31.13.86.51 --> whatsapp-cdn-shv-01-mxp1.fbcdn.net
- 157.240.203.60 --> whatsapp-cdn-shv-01-mxp2.fbcdn.net

For TCP:
- 157.240.203.60 --> whatsapp-cdn-shv-01-mxp2.fbcdn.net
  
For UDP:
- 31.13.86.51 --> whatsapp-cdn-shv-01-mxp1.fbcdn.net
- 157.240.203.60 --> whatsapp-cdn-shv-01-mxp2.fbcdn.net

## Filter

We set the filter to the ip streams using `ip.stream==66` to show only the stream towards the `31.13.86.51` ip address identifying the main whatsapp server and including both TCP and UDP protocols.

## Statistics analysis and sinthetic trace

Windows of `100ms` and every non empty window as an event.
Variables:

A<sub>i</sub>: time between the first packet of two windows 
B<sub>i</sub>: packets observed in a window
W<sub>i</sub>,<sub>j</sub>: size of frame `j` inside window `i`