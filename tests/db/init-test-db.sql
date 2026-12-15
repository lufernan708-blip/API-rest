CREATE ROLE api_test_user LOGIN PASSWORD 'api_test_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER DATABASE api_test OWNER TO api_test_user;
ALTER SCHEMA public OWNER TO api_test_user;
GRANT ALL ON SCHEMA public TO api_test_user;
