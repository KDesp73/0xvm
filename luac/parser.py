# SPDX-License-Identifier: MIT
"""Recursive-descent parser for the supported Lua subset."""

from .lexer import CompileError, Token, tokenize
from . import nodes


DATA_DIRECTIVES = {
    'bytes': 'DB',
    'words': 'DW',
    'quads': 'DQ',
}


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    @classmethod
    def from_source(cls, source: str) -> 'Parser':
        return cls(tokenize(source))

    def peek(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def at(self, kind: str, text: str | None = None) -> bool:
        token = self.peek()
        return token.kind == kind and (text is None or token.text == text)

    def accept(self, kind: str, text: str | None = None) -> Token | None:
        if self.at(kind, text):
            return self.advance()
        return None

    def expect(self, kind: str, text: str | None = None) -> Token:
        token = self.peek()
        if not self.at(kind, text):
            want = text if text is not None else kind
            raise CompileError(f'line {token.line}: expected {want}, got {token.text}')
        return self.advance()

    @staticmethod
    def located(node, token: Token):
        node.line = token.line
        return node

    def parse_program(self) -> list:
        statements = []
        while not self.at('EOF'):
            statements.append(self.parse_statement())
        return statements

    def parse_block(self, *terminators: str) -> list:
        statements = []
        while not any(self.at('KEYWORD', word) for word in terminators):
            if self.at('EOF'):
                token = self.peek()
                raise CompileError(f'line {token.line}: missing {" or ".join(terminators)}')
            statements.append(self.parse_statement())
        return statements

    def parse_args(self) -> list:
        args = []
        if not self.at('OP', ')'):
            args.append(self.parse_expr())
            while self.accept('OP', ','):
                args.append(self.parse_expr())
        self.expect('OP', ')')
        return args

    def parse_if_tail(self, token: Token):
        """Parse an `if`/`elseif` chain; the keyword is already consumed."""
        branches = []
        cond = self.parse_expr()
        self.expect('KEYWORD', 'then')
        branches.append((token, cond, self.parse_block('elseif', 'else', 'end')))

        while self.at('KEYWORD', 'elseif'):
            branch_token = self.advance()
            cond = self.parse_expr()
            self.expect('KEYWORD', 'then')
            branches.append(
                (branch_token, cond, self.parse_block('elseif', 'else', 'end'))
            )

        else_body = []
        if self.accept('KEYWORD', 'else'):
            else_body = self.parse_block('end')
        self.expect('KEYWORD', 'end')

        branch_token, cond, body = branches[-1]
        node = self.located(nodes.If(cond, body, else_body), branch_token)
        for branch_token, cond, body in reversed(branches[:-1]):
            node = self.located(nodes.If(cond, body, [node]), branch_token)
        return node

    def parse_function_tail(self, token: Token):
        """Parse a `function`/`local function` declaration after the keyword."""
        name = self.expect('IDENT').text
        self.expect('OP', '(')
        params = []
        if not self.at('OP', ')'):
            params.append(self.expect('IDENT').text)
            while self.accept('OP', ','):
                params.append(self.expect('IDENT').text)
        self.expect('OP', ')')
        body = self.parse_block('end')
        self.expect('KEYWORD', 'end')
        return self.located(nodes.Function(name, params, body), token)

    def parse_assign_target(self, name: str):
        target = nodes.Var(name)
        while self.accept('OP', '['):
            index = self.parse_expr()
            self.expect('OP', ']')
            target = nodes.Index(target, index)
        return target

    COMPOUND_OPS = {
        '+=': '+', '-=': '-', '*=': '*', '/=': '/', '%=': '%',
        '&=': '&', '|=': '|', '^=': '~', '<<=': '<<', '>>=': '>>',
    }

    def parse_statement(self):
        if self.accept('KEYWORD', 'import'):
            token = self.expect('STRING')
            return self.located(nodes.Import(token.value), token)

        if self.accept('KEYWORD', 'local'):
            token = self.tokens[self.pos - 1]
            if self.accept('KEYWORD', 'function'):
                return self.parse_function_tail(token)
            names = [self.expect('IDENT').text]
            while self.accept('OP', ','):
                names.append(self.expect('IDENT').text)
            exprs = []
            if self.accept('OP', '='):
                exprs.append(self.parse_expr())
                while self.accept('OP', ','):
                    exprs.append(self.parse_expr())
            if len(names) == 1:
                expr = exprs[0] if exprs else nodes.Int(0)
                return self.located(nodes.Local(names[0], expr), token)
            return self.located(nodes.LocalMulti(names, exprs), token)

        if self.accept('KEYWORD', 'const'):
            token = self.tokens[self.pos - 1]
            name = self.expect('IDENT').text
            self.expect('OP', '=')
            return self.located(nodes.Const(name, self.parse_expr()), token)

        if self.accept('KEYWORD', 'enum'):
            token = self.tokens[self.pos - 1]
            # enum { A, B = 3, C }  or enum NAME { ... } (NAME ignored as sugar)
            if self.at('IDENT') and self.tokens[self.pos + 1].kind == 'OP' and self.tokens[self.pos + 1].text == '{':
                self.advance()  # optional name
            self.expect('OP', '{')
            out = []
            next_value = 0
            first = True
            while not self.accept('OP', '}'):
                if not first:
                    self.expect('OP', ',')
                    if self.accept('OP', '}'):
                        break
                first = False
                item_token = self.expect('IDENT')
                if self.accept('OP', '='):
                    value_expr = self.parse_expr()
                else:
                    value_expr = nodes.Int(next_value)
                # track next numeric value if literal
                if isinstance(value_expr, nodes.Int):
                    next_value = value_expr.value + 1
                else:
                    # best-effort: leave next_value unchanged (user should set explicitly)
                    next_value = next_value + 1
                out.append(self.located(nodes.Const(item_token.text, value_expr), item_token))
            # return a synthetic block-like marker via a list? parse_program expects one node.
            # Instead wrap in a ConstGroup node? Simpler: store as first and stash rest.
            # We'll add a ConstGroup node.
            return self.located(nodes.ConstGroup(out), token)

        if self.at('KEYWORD', 'print'):
            token = self.advance()
            self.expect('OP', '(')
            exprs = []
            if not self.at('OP', ')'):
                exprs.append(self.parse_expr())
                while self.accept('OP', ','):
                    exprs.append(self.parse_expr())
            self.expect('OP', ')')
            return self.located(nodes.Print(exprs), token)

        if self.at('KEYWORD', 'if'):
            token = self.advance()
            return self.parse_if_tail(token)

        if self.at('KEYWORD', 'while'):
            token = self.advance()
            cond = self.parse_expr()
            self.expect('KEYWORD', 'do')
            body = self.parse_block('end')
            self.expect('KEYWORD', 'end')
            return self.located(nodes.While(cond, body), token)

        if self.at('KEYWORD', 'for'):
            token = self.advance()
            name = self.expect('IDENT').text
            self.expect('OP', '=')
            start = self.parse_expr()
            self.expect('OP', ',')
            limit = self.parse_expr()
            step = None
            if self.accept('OP', ','):
                step = self.parse_expr()
            self.expect('KEYWORD', 'do')
            body = self.parse_block('end')
            self.expect('KEYWORD', 'end')
            return self.located(nodes.For(name, start, limit, body, step), token)

        if self.at('KEYWORD', 'repeat'):
            token = self.advance()
            body = self.parse_block('until')
            self.expect('KEYWORD', 'until')
            cond = self.parse_expr()
            return self.located(nodes.Repeat(body, cond), token)

        if self.accept('KEYWORD', 'function'):
            token = self.tokens[self.pos - 1]
            return self.parse_function_tail(token)

        if self.accept('KEYWORD', 'return'):
            token = self.tokens[self.pos - 1]
            if (self.at('KEYWORD', 'end') or self.at('KEYWORD', 'else') or
                    self.at('KEYWORD', 'elseif') or self.at('KEYWORD', 'until') or
                    self.at('EOF')):
                return self.located(nodes.Return(), token)
            return self.located(nodes.Return(self.parse_expr()), token)

        if self.accept('KEYWORD', 'break'):
            token = self.tokens[self.pos - 1]
            return self.located(nodes.Break(), token)

        if self.accept('KEYWORD', 'continue'):
            token = self.tokens[self.pos - 1]
            return self.located(nodes.Continue(), token)

        if self.at('IDENT'):
            token = self.advance()
            name = token.text
            if self.accept('OP', '('):
                return self.located(nodes.Call(name, self.parse_args()), token)
            targets = [self.parse_assign_target(name)]
            while self.accept('OP', ','):
                target_name = self.expect('IDENT').text
                targets.append(self.parse_assign_target(target_name))

            # Compound assignment: x += expr  (single target only)
            op_token = self.peek()
            if (op_token.kind == 'OP' and op_token.text in self.COMPOUND_OPS and
                    len(targets) == 1):
                op = self.COMPOUND_OPS[self.advance().text]
                rhs = self.parse_expr()
                target = targets[0]
                if isinstance(target, nodes.Index):
                    # desugar a[i] += v  -> a[i] = a[i] + v
                    left = nodes.Index(target.base, target.index)
                    return self.located(
                        nodes.AssignIndex(target, nodes.Binary(op, left, rhs)), token
                    )
                left = nodes.Var(target.name)
                return self.located(
                    nodes.Assign(target.name, nodes.Binary(op, left, rhs)), token
                )

            self.expect('OP', '=')
            exprs = [self.parse_expr()]
            while self.accept('OP', ','):
                exprs.append(self.parse_expr())
            if len(targets) == 1 and len(exprs) == 1:
                target = targets[0]
                if isinstance(target, nodes.Index):
                    return self.located(
                        nodes.AssignIndex(target, exprs[0]), token
                    )
                return self.located(nodes.Assign(target.name, exprs[0]), token)
            return self.located(nodes.AssignMulti(targets, exprs), token)

        token = self.peek()
        raise CompileError(f'line {token.line}: unexpected statement starting with {token.text}')

    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        node = self.parse_and()
        while self.accept('KEYWORD', 'or'):
            node = nodes.Binary('or', node, self.parse_and())
        return node

    def parse_and(self):
        node = self.parse_comparison()
        while self.accept('KEYWORD', 'and'):
            node = nodes.Binary('and', node, self.parse_comparison())
        return node

    def parse_comparison(self):
        node = self.parse_bit_or()
        while self.at('OP') and self.peek().text in ('==', '~=', '<', '<=', '>', '>='):
            op = self.advance().text
            node = nodes.Binary(op, node, self.parse_bit_or())
        return node

    def parse_bit_or(self):
        node = self.parse_bit_xor()
        while self.at('OP', '|'):
            self.advance()
            node = nodes.Binary('|', node, self.parse_bit_xor())
        return node

    def parse_bit_xor(self):
        node = self.parse_bit_and()
        while self.at('OP', '~'):
            self.advance()
            node = nodes.Binary('~', node, self.parse_bit_and())
        return node

    def parse_bit_and(self):
        node = self.parse_shift()
        while self.at('OP', '&'):
            self.advance()
            node = nodes.Binary('&', node, self.parse_shift())
        return node

    def parse_shift(self):
        node = self.parse_additive()
        while self.at('OP') and self.peek().text in ('<<', '>>'):
            op = self.advance().text
            node = nodes.Binary(op, node, self.parse_additive())
        return node

    def parse_additive(self):
        node = self.parse_multiplicative()
        while self.at('OP') and self.peek().text in ('+', '-'):
            op = self.advance().text
            node = nodes.Binary(op, node, self.parse_multiplicative())
        return node

    def parse_multiplicative(self):
        node = self.parse_unary()
        while self.at('OP') and self.peek().text in ('*', '/', '%'):
            op = self.advance().text
            node = nodes.Binary(op, node, self.parse_unary())
        return node

    def parse_unary(self):
        if self.at('OP', '-') or self.at('OP', '~'):
            op = self.advance().text
            return nodes.Unary(op, self.parse_unary())
        if self.accept('KEYWORD', 'not'):
            return nodes.Unary('not', self.parse_unary())
        return self.parse_primary()

    def parse_primary(self):
        token = self.peek()
        if self.accept('OP', '#'):
            # length/count: #name or #expr
            inner = self.parse_unary()
            node = nodes.Len(inner)
        elif self.accept('INT'):
            node = nodes.Int(token.value)
        elif self.accept('STRING'):
            node = nodes.Str(token.value)
        elif self.accept('KEYWORD', 'true'):
            node = nodes.Int(1)
        elif self.accept('KEYWORD', 'false'):
            node = nodes.Int(0)
        elif self.accept('IDENT'):
            if self.accept('OP', '('):
                node = nodes.Call(token.text, self.parse_args())
            elif token.text in DATA_DIRECTIVES and (self.at('OP', '{') or self.at('STRING')):
                if self.accept('OP', '{'):
                    values = []
                    if not self.at('OP', '}'):
                        values.append(self.parse_expr())
                        while self.accept('OP', ','):
                            values.append(self.parse_expr())
                    self.expect('OP', '}')
                    node = nodes.Data(DATA_DIRECTIVES[token.text], values)
                else:
                    sval = self.expect('STRING').value
                    values = [nodes.Int(ord(ch)) for ch in sval]
                    node = nodes.Data(DATA_DIRECTIVES[token.text], values)
            else:
                node = nodes.Var(token.text)
        elif self.accept('OP', '('):
            node = self.parse_expr()
            self.expect('OP', ')')
        else:
            raise CompileError(f'line {token.line}: expected expression, got {token.text}')

        while self.accept('OP', '['):
            index = self.parse_expr()
            self.expect('OP', ']')
            node = nodes.Index(node, index)
        return node
