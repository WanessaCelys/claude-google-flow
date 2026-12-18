# Segurança

## Como avisar um problema

Achou algo que possa gastar créditos sem confirmação, expor a sua conta Google ou mexer em arquivos que não deveria? **Não abra uma issue pública.** Use o botão **"Report a vulnerability"** na aba *Security* deste repositório (relato privado do GitHub). Responderemos o quanto antes.

## O que a skill faz e não faz

- Roda só no seu computador. O robô fala apenas com o Google Flow (`flow.google.com`) e com o Chrome local dele. A página do storyboard, ao abrir no navegador, baixa as fontes de letra do Google Fonts (`fonts.googleapis.com` e `fonts.gstatic.com`); nada do projeto vai junto.
- Nunca lê, grava ou envia senha, cookie ou token. O login é feito por você na janela do Chrome.
- Só gasta créditos depois da sua confirmação, confere o preço que o Flow mostra antes de gerar e nunca clica em "Fazer upgrade", "Adicionar créditos" nem "Refazer extensão" (este cobra na hora, sem confirmar).
- Enquanto a janela do robô está aberta, programas do seu próprio computador podem controlá-la (sites não). Feche com `flow.py fechar` quando terminar e não use em computador compartilhado.
- Os termos do Google costumam proibir automação e o uso de várias contas para somar créditos. O uso da conta é responsabilidade de quem usa.
