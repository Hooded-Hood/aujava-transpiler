#include <stdio.h>
#include <stdlib.h>

struct Main;

struct Main {
};

struct Main* new_Main(void);
void Main_function_main(char** args);

struct Main* new_Main(void) {
    struct Main* self = (struct Main*) malloc(sizeof(struct Main));
    return self;
}

void Main_function_main(char** args) {
    int _t_1 = 2;
    printf("%d\n", _t_1);
}

int main(int argc, char** argv) {
    (void)argc;
    Main_function_main(argv);
    return 0;
}
