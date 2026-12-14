# Sistema de Patrimônio — Igreja

Aplicação em **Streamlit** para controle patrimonial, inventário, baixas, empréstimos com geração de termo em PDF e histórico de devoluções, preparada para rodar localmente com **SQLite** ou na nuvem com **PostgreSQL (Neon)**.

## Estrutura do projeto

- `app.py`: Interface principal em Streamlit, painéis, filtros, empréstimos e devoluções.
- `database.py`: Camada de acesso a dados compatível com SQLite (local) e PostgreSQL (nuvem via `DATABASE_URL`).
- `pdf_termo.py`: Geração dos termos de responsabilidade de empréstimo em PDF.
- `requirements.txt`: Dependências Python do projeto.

## Como rodar localmente

1. Instale as dependências:
   ```bash
   pip install -r requirements.txt
   ```
2. Inicie o aplicativo:
   ```bash
   streamlit run app.py
   ```
   *(Sem `DATABASE_URL` configurada, o sistema usa automaticamente o arquivo local `patrimonio_igreja.db`.)*

## Como usar com Neon + Streamlit Community Cloud

1. Crie um banco PostgreSQL gratuito no **Neon** e copie a string de conexão (`DATABASE_URL`).
2. Envie este repositório para o **GitHub**.
3. Crie o app no **Streamlit Community Cloud** apontando para `app.py`.
4. Em **Settings > Secrets** no Streamlit Cloud, adicione:
   ```toml
   DATABASE_URL = "sua-connection-string-do-neon"
   ```